from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from apps.academics.models import Enrollment
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.notifications.services import notify_quiz_result
from apps.quizzes.models import (
    Answer,
    Question,
    Quiz,
    QuizAttempt,
    QuizVersion,
    VersionChoice,
    VersionQuestion,
)
from apps.rankings.services import award_quiz_attempt_points
from apps.students.models import StudentProfile


class QuizServiceError(Exception):
    pass


def _validate_question_set(questions):
    if not questions:
        raise QuizServiceError("Add at least one question before publishing.")
    for question in questions:
        if question.question_type not in Question.Type.values:
            raise QuizServiceError(f"Question {question.position} has an unsupported type.")
        choices = list(question.choices.all())
        if question.question_type == Question.Type.SHORT_ANSWER:
            if choices:
                raise QuizServiceError(
                    f"Short-answer question {question.position} cannot have choices."
                )
            continue
        correct_count = sum(choice.is_correct for choice in choices)
        if len(choices) < 2:
            raise QuizServiceError(f"Question {question.position} must have at least two choices.")
        if correct_count < 1:
            raise QuizServiceError(f"Question {question.position} needs a correct choice.")
        if question.question_type == question.Type.SINGLE_CHOICE and correct_count != 1:
            raise QuizServiceError(
                f"Single-choice question {question.position} must have exactly one correct choice."
            )


@transaction.atomic
def publish_quiz(quiz_id, actor):
    if not actor.is_superuser and actor.role not in {User.Role.ADMIN, User.Role.SUPERADMIN}:
        raise PermissionDenied("Only center administrators can publish quizzes.")
    quiz = Quiz.objects.select_for_update().get(pk=quiz_id)
    if quiz.status == Quiz.Status.ARCHIVED or not quiz.is_active:
        raise QuizServiceError("Archived or inactive quizzes cannot be published.")
    questions = list(quiz.questions.prefetch_related("choices").order_by("position"))
    _validate_question_set(questions)

    version_number = (
        quiz.versions.order_by("-version_number").values_list("version_number", flat=True).first()
        or 0
    ) + 1
    version = QuizVersion.objects.create(
        quiz=quiz,
        version_number=version_number,
        duration_seconds=quiz.duration_seconds,
        attempt_limit=quiz.attempt_limit,
        published_at=timezone.now(),
    )
    for question in questions:
        version_question = VersionQuestion.objects.create(
            version=version,
            question_type=question.question_type,
            prompt=question.prompt,
            explanation=question.explanation,
            points=question.points,
            position=question.position,
        )
        VersionChoice.objects.bulk_create(
            [
                VersionChoice(
                    question=version_question,
                    text=choice.text,
                    is_correct=choice.is_correct,
                    position=choice.position,
                )
                for choice in question.choices.all()
            ]
        )

    quiz.status = Quiz.Status.PUBLISHED
    quiz.save(update_fields=["status", "updated_at"])
    record_event(
        AuditEvent.EventType.QUIZ_PUBLISHED,
        actor=actor,
        target=version,
        details={"quiz_id": quiz.pk, "version_number": version_number},
    )
    return version


def _get_approved_student(actor):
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


@transaction.atomic
def start_attempt(quiz_id, actor):
    student = _get_approved_student(actor)
    try:
        quiz = (
            Quiz.objects.select_for_update()
            .select_related("course")
            .get(pk=quiz_id, status=Quiz.Status.PUBLISHED, is_active=True)
        )
    except Quiz.DoesNotExist as error:
        raise QuizServiceError("This quiz is not available.") from error
    if quiz.course_id and (not quiz.course.is_active or quiz.course.status != "published"):
        raise QuizServiceError("The course for this quiz is not currently available.")
    if (
        quiz.course_id
        and not Enrollment.objects.filter(
            student=student,
            course=quiz.course,
            status=Enrollment.Status.ACTIVE,
        ).exists()
    ):
        raise QuizServiceError("An active course enrollment is required for this quiz.")

    active_attempt = (
        QuizAttempt.objects.filter(
            student=student,
            version__quiz=quiz,
            competition_registration__isnull=True,
            status=QuizAttempt.Status.IN_PROGRESS,
        )
        .select_related("version__quiz")
        .first()
    )
    if active_attempt is not None:
        return active_attempt

    now = timezone.now()
    version = quiz.versions.filter(published_at__lte=now).order_by("-version_number").first()
    if version is None:
        raise QuizServiceError("This quiz has no published version.")
    attempts_used = QuizAttempt.objects.filter(
        student=student,
        version__quiz=quiz,
        competition_registration__isnull=True,
    ).count()
    if attempts_used >= version.attempt_limit:
        raise QuizServiceError("The attempt limit for this quiz has been reached.")

    return QuizAttempt.objects.create(
        version=version,
        student=student,
        started_at=now,
        deadline_at=now + timedelta(seconds=version.duration_seconds),
    )


def _finalize_attempt(attempt, actor, expired=False):
    answers = {
        answer.question_id: answer
        for answer in attempt.answers.prefetch_related("selected_choices")
    }
    score = Decimal(0)
    max_score = Decimal(0)
    needs_review = False

    for question in attempt.version.questions.prefetch_related("choices"):
        max_score += question.points
        answer = answers.get(question.pk)
        if answer is None:
            continue
        if question.question_type == Question.Type.SHORT_ANSWER:
            if answer.response_text.strip():
                answer.is_correct = None
                answer.points_awarded = Decimal(0)
                needs_review = True
            else:
                answer.is_correct = False
                answer.points_awarded = Decimal(0)
            answer.save(update_fields=["is_correct", "points_awarded", "updated_at"])
            continue

        selected_ids = set(answer.selected_choices.values_list("pk", flat=True))
        correct_ids = set(question.choices.filter(is_correct=True).values_list("pk", flat=True))
        answer.is_correct = selected_ids == correct_ids
        answer.points_awarded = question.points if answer.is_correct else Decimal(0)
        score += answer.points_awarded
        answer.save(update_fields=["is_correct", "points_awarded", "updated_at"])

    attempt.status = QuizAttempt.Status.EXPIRED if expired else QuizAttempt.Status.SUBMITTED
    attempt.submitted_at = timezone.now()
    attempt.score = score
    attempt.max_score = max_score
    attempt.needs_review = needs_review
    attempt.save(
        update_fields=[
            "status",
            "submitted_at",
            "score",
            "max_score",
            "needs_review",
            "updated_at",
        ]
    )
    record_event(
        AuditEvent.EventType.QUIZ_ATTEMPT_SUBMITTED,
        actor=actor,
        target=attempt,
        details={
            "quiz_id": attempt.version.quiz_id,
            "version_number": attempt.version.version_number,
            "expired": expired,
        },
    )
    award_quiz_attempt_points(attempt, actor)
    if not attempt.needs_review:
        notify_quiz_result(attempt)
    return attempt


def save_answer(attempt_id, question_id, selected_choice_ids, response_text, actor):
    with transaction.atomic():
        student = _get_approved_student(actor)
        try:
            attempt = (
                QuizAttempt.objects.select_for_update()
                .select_related("version__quiz")
                .get(pk=attempt_id, student=student)
            )
        except QuizAttempt.DoesNotExist as error:
            raise QuizServiceError("Quiz attempt was not found.") from error
        if attempt.status != QuizAttempt.Status.IN_PROGRESS:
            raise QuizServiceError("This quiz attempt is already closed.")

        now = timezone.now()
        if now >= attempt.deadline_at:
            _finalize_attempt(attempt, actor, expired=True)
            expired = True
        else:
            expired = False
            try:
                question = attempt.version.questions.get(pk=question_id)
            except VersionQuestion.DoesNotExist as error:
                raise QuizServiceError("Question does not belong to this quiz attempt.") from error

            selected_ids = set(selected_choice_ids)
            choices = list(question.choices.filter(pk__in=selected_ids))
            if len(choices) != len(selected_ids):
                raise QuizServiceError(
                    "One or more selected choices do not belong to this question."
                )
            if question.question_type == Question.Type.SHORT_ANSWER and selected_ids:
                raise QuizServiceError("Short-answer questions do not accept selected choices.")
            if question.question_type == Question.Type.SINGLE_CHOICE and len(selected_ids) > 1:
                raise QuizServiceError("Select at most one choice for this question.")
            if question.question_type != Question.Type.SHORT_ANSWER and response_text.strip():
                raise QuizServiceError("Choice questions do not accept free-text answers.")
            if len(response_text) > 5000:
                raise QuizServiceError("Answer text cannot exceed 5000 characters.")

            answer, _ = Answer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={
                    "response_text": response_text.strip(),
                    "answered_at": now,
                    "is_correct": None,
                    "points_awarded": Decimal(0),
                },
            )
            answer.selected_choices.set(choices)
    if expired:
        return None
    return answer


@transaction.atomic
def submit_attempt(attempt_id, actor):
    student = _get_approved_student(actor)
    try:
        attempt = (
            QuizAttempt.objects.select_for_update()
            .select_related("version__quiz")
            .get(pk=attempt_id, student=student)
        )
    except QuizAttempt.DoesNotExist as error:
        raise QuizServiceError("Quiz attempt was not found.") from error
    if attempt.status != QuizAttempt.Status.IN_PROGRESS:
        return attempt
    return _finalize_attempt(
        attempt,
        actor,
        expired=timezone.now() >= attempt.deadline_at,
    )


@transaction.atomic
def review_answer(answer_id, points_awarded, reviewer, note=""):
    if not reviewer.is_superuser and reviewer.role not in {User.Role.ADMIN, User.Role.SUPERADMIN}:
        raise PermissionDenied("Only center administrators can review quiz answers.")
    try:
        attempt_id = Answer.objects.values_list("attempt_id", flat=True).get(pk=answer_id)
        attempt = QuizAttempt.objects.select_for_update().get(pk=attempt_id)
        answer = (
            Answer.objects.select_for_update()
            .select_related("question")
            .get(
                pk=answer_id,
                attempt=attempt,
            )
        )
    except Answer.DoesNotExist as error:
        raise QuizServiceError("Quiz answer was not found.") from error
    if answer.question.question_type != Question.Type.SHORT_ANSWER:
        raise QuizServiceError("Only short answers can be reviewed manually.")
    if answer.attempt.status not in {QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED}:
        raise QuizServiceError("Submit the quiz attempt before reviewing answers.")
    if points_awarded < 0 or points_awarded > answer.question.points:
        raise DjangoValidationError("Awarded points must be between zero and the question maximum.")

    answer.points_awarded = points_awarded
    answer.is_correct = points_awarded == answer.question.points
    answer.reviewed_by = reviewer
    answer.reviewed_at = timezone.now()
    answer.review_note = note.strip()
    answer.full_clean()
    answer.save(
        update_fields=[
            "points_awarded",
            "is_correct",
            "reviewed_by",
            "reviewed_at",
            "review_note",
            "updated_at",
        ]
    )

    attempt.score = sum(
        attempt.answers.values_list("points_awarded", flat=True),
        start=Decimal(0),
    )
    attempt.needs_review = attempt.answers.filter(
        question__question_type=Question.Type.SHORT_ANSWER,
        response_text__gt="",
        reviewed_at__isnull=True,
    ).exists()
    attempt.save(update_fields=["score", "needs_review", "updated_at"])
    if not attempt.needs_review:
        award_quiz_attempt_points(attempt, reviewer)
        notify_quiz_result(attempt)
    record_event(
        AuditEvent.EventType.QUIZ_ANSWER_REVIEWED,
        actor=reviewer,
        target=answer,
        details={
            "attempt_id": attempt.pk,
            "points_awarded": str(points_awarded),
        },
    )
    return answer
