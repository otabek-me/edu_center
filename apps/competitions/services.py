from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.academics.models import Enrollment
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.notifications.services import (
    notify_competition_registration,
    notify_competition_result,
)
from apps.quizzes.models import QuizAttempt
from apps.rankings.services import award_competition_result_points, issue_certificate
from apps.students.models import StudentProfile


class CompetitionServiceError(Exception):
    pass


def _approved_student(actor):
    if (
        not actor.is_authenticated
        or actor.role != User.Role.STUDENT
        or actor.status != User.Status.ACTIVE
        or not actor.is_active
    ):
        raise PermissionDenied("An active, approved student account is required.")
    try:
        student = StudentProfile.objects.get(user=actor)
    except StudentProfile.DoesNotExist as error:
        raise PermissionDenied("A student profile is required.") from error
    if student.application_status != StudentProfile.ApplicationStatus.APPROVED:
        raise PermissionDenied("Student application must be approved.")
    return student


def _check_quiz_eligibility(competition, student):
    course = competition.quiz_version.quiz.course
    if course and (
        not course.is_active
        or course.status != "published"
        or not Enrollment.objects.filter(
            student=student,
            course=course,
            status=Enrollment.Status.ACTIVE,
        ).exists()
    ):
        raise CompetitionServiceError("An active course enrollment is required.")


@transaction.atomic
def register_student(competition_id, actor):
    student = _approved_student(actor)
    try:
        competition = (
            Competition.objects.select_for_update()
            .select_related("quiz_version__quiz__course")
            .get(pk=competition_id, status=Competition.Status.PUBLISHED)
        )
    except Competition.DoesNotExist as error:
        raise CompetitionServiceError("This competition is not available.") from error

    existing = CompetitionRegistration.objects.filter(
        competition=competition, student=student
    ).first()
    if existing:
        if existing.status == CompetitionRegistration.Status.REGISTERED:
            return existing, False
        if existing.status == CompetitionRegistration.Status.PENDING_PAYMENT:
            raise CompetitionServiceError("Complete the registration payment first.")
        raise CompetitionServiceError("This registration is no longer active.")

    now = timezone.now()
    if now >= competition.registration_deadline or now >= competition.starts_at:
        raise CompetitionServiceError("The registration period has ended.")
    _check_quiz_eligibility(competition, student)
    if competition.entry_fee > 0:
        raise CompetitionServiceError("This competition requires payment before registration.")
    if (
        competition.max_participants is not None
        and competition.registrations.filter(
            status__in=(
                CompetitionRegistration.Status.REGISTERED,
                CompetitionRegistration.Status.PENDING_PAYMENT,
            )
        ).count()
        >= competition.max_participants
    ):
        raise CompetitionServiceError("This competition has reached its participant limit.")

    registration = CompetitionRegistration.objects.create(
        competition=competition,
        student=student,
    )
    record_event(
        AuditEvent.EventType.COMPETITION_REGISTERED,
        actor=actor,
        target=registration,
        details={"competition_id": competition.pk},
    )
    notify_competition_registration(registration)
    return registration, True


@transaction.atomic
def start_competition_attempt(competition_id, actor):
    student = _approved_student(actor)
    try:
        competition = (
            Competition.objects.select_for_update()
            .select_related("quiz_version__quiz__course")
            .get(pk=competition_id, status=Competition.Status.PUBLISHED)
        )
        registration = CompetitionRegistration.objects.select_for_update().get(
            competition=competition,
            student=student,
            status=CompetitionRegistration.Status.REGISTERED,
        )
    except Competition.DoesNotExist as error:
        raise CompetitionServiceError("This competition is not available.") from error
    except CompetitionRegistration.DoesNotExist as error:
        raise CompetitionServiceError("Register for the competition before starting.") from error

    _check_quiz_eligibility(competition, student)
    attempts = QuizAttempt.objects.filter(competition_registration=registration)
    active_attempt = attempts.filter(status=QuizAttempt.Status.IN_PROGRESS).first()
    if active_attempt:
        return active_attempt

    now = timezone.now()
    if now < competition.starts_at:
        raise CompetitionServiceError("The competition has not started yet.")
    if now >= competition.ends_at or competition.results_published_at:
        raise CompetitionServiceError("The competition has ended.")

    attempt_limit = (
        competition.quiz_version.attempt_limit if competition.allow_multiple_attempts else 1
    )
    if attempts.count() >= attempt_limit:
        raise CompetitionServiceError("The competition attempt limit has been reached.")

    duration = competition.time_limit_seconds or competition.quiz_version.duration_seconds
    deadline_at = min(now + timedelta(seconds=duration), competition.ends_at)
    return QuizAttempt.objects.create(
        version=competition.quiz_version,
        student=student,
        competition_registration=registration,
        started_at=now,
        deadline_at=deadline_at,
    )


def competition_attempt_state(competition_id, actor):
    student = _approved_student(actor)
    try:
        competition = Competition.objects.get(
            pk=competition_id, status=Competition.Status.PUBLISHED
        )
        registration = CompetitionRegistration.objects.get(
            competition=competition,
            student=student,
            status=CompetitionRegistration.Status.REGISTERED,
        )
    except Competition.DoesNotExist as error:
        raise CompetitionServiceError("This competition is not available.") from error
    except CompetitionRegistration.DoesNotExist as error:
        raise CompetitionServiceError("Register for the competition before starting.") from error

    attempts = registration.attempts.select_related("version__quiz")
    latest_attempt = attempts.first()
    has_active_attempt = bool(
        latest_attempt and latest_attempt.status == QuizAttempt.Status.IN_PROGRESS
    )
    attempt_limit = (
        competition.quiz_version.attempt_limit if competition.allow_multiple_attempts else 1
    )
    now = timezone.now()
    can_start = has_active_attempt or (
        not competition.results_published_at
        and competition.starts_at <= now < competition.ends_at
        and attempts.count() < attempt_limit
    )
    return {
        "registration_id": registration.pk,
        "latest_attempt": latest_attempt,
        "attempts_used": attempts.count(),
        "attempt_limit": attempt_limit,
        "can_start": can_start,
    }


def competition_quiz_version(competition_id, actor):
    student = _approved_student(actor)
    try:
        registration = CompetitionRegistration.objects.select_related(
            "competition__quiz_version__quiz__course"
        ).get(
            competition_id=competition_id,
            competition__status=Competition.Status.PUBLISHED,
            student=student,
            status=CompetitionRegistration.Status.REGISTERED,
        )
    except CompetitionRegistration.DoesNotExist as error:
        raise CompetitionServiceError("Register for the competition before starting.") from error
    competition = registration.competition
    _check_quiz_eligibility(competition, student)
    has_active_attempt = registration.attempts.filter(
        status=QuizAttempt.Status.IN_PROGRESS
    ).exists()
    if not has_active_attempt:
        raise CompetitionServiceError("Start a competition attempt before viewing questions.")
    return competition.quiz_version


def _attempt_elapsed_seconds(attempt):
    end_time = min(attempt.submitted_at or timezone.now(), attempt.deadline_at)
    return max(0, int((end_time - attempt.started_at).total_seconds()))


def publish_competition_results(competition_id, actor):
    if not actor.is_superuser and actor.role not in {User.Role.ADMIN, User.Role.SUPERADMIN}:
        raise PermissionDenied("Only center administrators can publish competition results.")
    try:
        competition = Competition.objects.get(pk=competition_id)
    except Competition.DoesNotExist as error:
        raise CompetitionServiceError("Competition was not found.") from error

    now = timezone.now()
    if competition.status != Competition.Status.PUBLISHED:
        raise CompetitionServiceError("Only published competitions can have results published.")
    if now < competition.ends_at:
        raise CompetitionServiceError("Results cannot be published before the competition ends.")
    if competition.results_published_at:
        raise CompetitionServiceError("Competition results have already been published.")

    active_attempts = list(
        QuizAttempt.objects.filter(
            competition_registration__competition=competition,
            status=QuizAttempt.Status.IN_PROGRESS,
        ).select_related("student__user")
    )
    from apps.quizzes.services import submit_attempt

    for attempt in active_attempts:
        submit_attempt(attempt.pk, attempt.student.user)

    return _publish_results_after_attempts(competition_id, actor)


@transaction.atomic
def _publish_results_after_attempts(competition_id, actor):
    competition = Competition.objects.select_for_update().get(pk=competition_id)
    now = timezone.now()
    if competition.status != Competition.Status.PUBLISHED:
        raise CompetitionServiceError("Only published competitions can have results published.")
    if now < competition.ends_at:
        raise CompetitionServiceError("Results cannot be published before the competition ends.")
    if competition.results_published_at:
        raise CompetitionServiceError("Competition results have already been published.")
    attempts = list(
        QuizAttempt.objects.select_for_update().filter(
            competition_registration__competition=competition
        )
    )
    if any(attempt.needs_review for attempt in attempts):
        raise CompetitionServiceError("Review all short answers before publishing results.")

    results = []
    registrations = competition.registrations.filter(
        status=CompetitionRegistration.Status.REGISTERED
    ).select_related("student")
    for registration in registrations:
        attempts = list(
            registration.attempts.filter(
                status__in=(QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED),
                needs_review=False,
            )
        )
        if not attempts:
            continue
        best_attempt = min(
            attempts,
            key=lambda attempt: (
                -attempt.score,
                _attempt_elapsed_seconds(attempt),
                attempt.submitted_at,
                registration.student_id,
            ),
        )
        score = best_attempt.score
        result, _ = CompetitionResult.objects.update_or_create(
            registration=registration,
            defaults={
                "attempt": best_attempt,
                "score": score,
                "max_score": best_attempt.max_score,
                "elapsed_seconds": _attempt_elapsed_seconds(best_attempt),
                "passed": competition.passing_score is None or score >= competition.passing_score,
                "rank": None,
            },
        )
        results.append(result)

    results.sort(
        key=lambda result: (
            -result.score,
            result.elapsed_seconds,
            result.attempt.submitted_at,
            result.registration.student_id,
        )
    )
    for rank, result in enumerate(results, start=1):
        result.rank = rank
        result.save(update_fields=["rank", "updated_at"])
        award_competition_result_points(result, actor)
        certificate = issue_certificate(result)
        notify_competition_result(result, certificate)

    competition.results_published_at = now
    competition.save(update_fields=["results_published_at", "updated_at"])
    record_event(
        AuditEvent.EventType.COMPETITION_RESULTS_PUBLISHED,
        actor=actor,
        target=competition,
        details={"result_count": len(results)},
    )
    return results
