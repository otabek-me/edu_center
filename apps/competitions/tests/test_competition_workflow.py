from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.competitions.models import Competition, CompetitionResult
from apps.competitions.services import (
    CompetitionServiceError,
    publish_competition_results,
    register_student,
    start_competition_attempt,
)
from apps.notifications.models import Notification
from apps.quizzes.models import Choice, Question, Quiz, QuizAttempt
from apps.quizzes.services import (
    publish_quiz,
    review_answer,
    save_answer,
    start_attempt,
    submit_attempt,
)
from apps.rankings.models import Certificate, PointTransaction
from apps.students.services import review_application


@pytest.fixture
def competition_data(db):
    admin = User.objects.create_user(
        "competition-admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    quiz = Quiz.objects.create(
        title="Competition quiz",
        slug="competition-quiz",
        duration_seconds=300,
        attempt_limit=3,
    )
    question = Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SINGLE_CHOICE,
        prompt="What is 2 + 2?",
        points=Decimal("2.00"),
        position=1,
    )
    Choice.objects.create(question=question, text="4", is_correct=True, position=1)
    Choice.objects.create(question=question, text="5", position=2)
    version = publish_quiz(quiz.pk, admin)
    now = timezone.now()
    competition = Competition.objects.create(
        title="Math challenge",
        slug="math-challenge",
        description="A friendly challenge.",
        quiz_version=version,
        starts_at=now + timedelta(hours=1),
        ends_at=now + timedelta(hours=2),
        registration_deadline=now + timedelta(minutes=30),
        max_participants=1,
        time_limit_seconds=120,
        passing_score=Decimal("2.00"),
        status=Competition.Status.PUBLISHED,
    )
    return admin, quiz, version, competition


def _approved_student(admin, email="competition-student@example.com"):
    user = User.objects.create_user(
        email,
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    review_application(user.student_profile.pk, admin, approved=True)
    return user


@pytest.mark.django_db
def test_registration_is_idempotent_and_respects_participant_limit(competition_data):
    admin, _, _, competition = competition_data
    student = _approved_student(admin)
    registration, created = register_student(competition.pk, student)
    duplicate, duplicate_created = register_student(competition.pk, student)

    assert created is True
    assert duplicate_created is False
    assert duplicate.pk == registration.pk
    assert competition.registrations.count() == 1
    assert (
        Notification.objects.filter(
            user=student,
            kind=Notification.Kind.COMPETITION_REGISTRATION,
        ).count()
        == 1
    )
    assert (
        AuditEvent.objects.filter(event_type=AuditEvent.EventType.COMPETITION_REGISTERED).count()
        == 1
    )

    other_student = _approved_student(admin, "second-competition-student@example.com")
    with pytest.raises(CompetitionServiceError, match="participant limit"):
        register_student(competition.pk, other_student)


@pytest.mark.django_db
def test_registration_requires_an_approved_student(competition_data):
    _, _, _, competition = competition_data
    pending = User.objects.create_user(
        "pending-competition-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )

    with pytest.raises(PermissionDenied, match="approved"):
        register_student(competition.pk, pending)


@pytest.mark.django_db
def test_competition_attempt_is_scoped_and_resumes_idempotently(competition_data):
    admin, quiz, version, competition = competition_data
    student = _approved_student(admin)
    registration, _ = register_student(competition.pk, student)

    with pytest.raises(CompetitionServiceError, match="not started"):
        start_competition_attempt(competition.pk, student)

    now = timezone.now()
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(hours=1)
    competition.save(update_fields=["registration_deadline", "starts_at", "ends_at", "updated_at"])

    attempt = start_competition_attempt(competition.pk, student)
    resumed = start_competition_attempt(competition.pk, student)
    assert attempt.pk == resumed.pk
    assert attempt.version_id == version.pk
    assert attempt.competition_registration_id == registration.pk
    assert attempt.deadline_at <= competition.ends_at

    normal_attempt = start_attempt(quiz.pk, student)
    assert normal_attempt.competition_registration_id is None
    assert QuizAttempt.objects.filter(student=student.student_profile).count() == 2


@pytest.mark.django_db
def test_published_results_use_best_score_and_are_not_visible_before_release(
    competition_data, monkeypatch, client
):
    admin, _, version, competition = competition_data
    competition.certificates_enabled = True
    competition.save(update_fields=["certificates_enabled", "updated_at"])
    student = _approved_student(admin)
    registration, _ = register_student(competition.pk, student)
    now = timezone.now()
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(minutes=1)
    competition.save(update_fields=["registration_deadline", "starts_at", "ends_at", "updated_at"])

    attempt = start_competition_attempt(competition.pk, student)
    question = version.questions.get()
    correct_choice = question.choices.get(is_correct=True)
    save_answer(attempt.pk, question.pk, [correct_choice.pk], "", student)
    submit_attempt(attempt.pk, student)
    assert not PointTransaction.objects.filter(student=student.student_profile).exists()
    assert not Notification.objects.filter(
        user=student,
        kind=Notification.Kind.QUIZ_RESULT,
    ).exists()

    anonymous_client = APIClient()
    leaderboard_url = reverse("competitions_api:leaderboard", kwargs={"slug": competition.slug})
    assert anonymous_client.get(leaderboard_url).status_code == 400
    assert not CompetitionResult.objects.filter(registration=registration).exists()

    published_at = competition.ends_at + timedelta(seconds=1)
    monkeypatch.setattr("apps.competitions.services.timezone.now", lambda: published_at)
    results = publish_competition_results(competition.pk, admin)
    result = results[0]

    assert result.rank == 1
    assert result.score == Decimal("2.00")
    assert result.elapsed_seconds <= competition.time_limit_seconds
    assert result.passed is True
    assert PointTransaction.objects.filter(
        student=student.student_profile,
        competition_result=result,
    ).get().points == Decimal("2.00")
    certificate = Certificate.objects.get(competition_result=result)
    assert certificate.verification_code
    result_notification = Notification.objects.get(
        user=student,
        kind=Notification.Kind.COMPETITION_RESULT,
    )
    assert result_notification.target_url == reverse(
        "rankings:certificate",
        kwargs={"code": certificate.verification_code},
    )
    assert (
        anonymous_client.get(
            reverse("rankings:certificate", kwargs={"code": certificate.verification_code})
        ).status_code
        == 200
    )
    assert competition.results_published_at is None
    competition.refresh_from_db()
    assert competition.results_published_at == published_at
    leaderboard = anonymous_client.get(leaderboard_url)
    assert leaderboard.status_code == 200
    assert leaderboard.data[0]["rank"] == 1

    with pytest.raises(CompetitionServiceError, match="already been published"):
        publish_competition_results(competition.pk, admin)


@pytest.mark.django_db
def test_multiple_attempt_competition_uses_best_score(competition_data, monkeypatch):
    admin, _, version, competition = competition_data
    student = _approved_student(admin)
    competition.allow_multiple_attempts = True
    competition.save(update_fields=["allow_multiple_attempts", "updated_at"])
    register_student(competition.pk, student)

    now = timezone.now()
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(minutes=1)
    competition.save(update_fields=["registration_deadline", "starts_at", "ends_at", "updated_at"])
    question = version.questions.get()
    wrong_choice = question.choices.get(is_correct=False)
    correct_choice = question.choices.get(is_correct=True)
    attempts = []
    for choice in (wrong_choice, correct_choice):
        attempt = start_competition_attempt(competition.pk, student)
        save_answer(attempt.pk, question.pk, [choice.pk], "", student)
        attempts.append(submit_attempt(attempt.pk, student))

    assert competition.registrations.get(student=student.student_profile).attempts.count() == 2
    monkeypatch.setattr(
        "apps.competitions.services.timezone.now",
        lambda: competition.ends_at + timedelta(seconds=1),
    )
    result = publish_competition_results(competition.pk, admin)[0]
    assert result.attempt_id == attempts[1].pk
    assert result.score == Decimal("2.00")


@pytest.mark.django_db
def test_results_wait_for_manual_answer_review(competition_data, monkeypatch):
    admin, _, _, _ = competition_data
    quiz = Quiz.objects.create(
        title="Written competition quiz",
        slug="written-competition-quiz",
        duration_seconds=300,
    )
    question = Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SHORT_ANSWER,
        prompt="Explain the answer.",
        points=Decimal("1.00"),
        position=1,
    )
    version = publish_quiz(quiz.pk, admin)
    now = timezone.now()
    competition = Competition.objects.create(
        title="Written challenge",
        slug="written-challenge",
        quiz_version=version,
        starts_at=now + timedelta(hours=1),
        ends_at=now + timedelta(hours=2),
        registration_deadline=now + timedelta(minutes=30),
        status=Competition.Status.PUBLISHED,
    )
    student = _approved_student(admin)
    register_student(competition.pk, student)
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(minutes=1)
    competition.save(update_fields=["registration_deadline", "starts_at", "ends_at", "updated_at"])
    attempt = start_competition_attempt(competition.pk, student)
    answer = save_answer(attempt.pk, question.pk, [], "A detailed answer.", student)
    submit_attempt(attempt.pk, student)

    monkeypatch.setattr(
        "apps.competitions.services.timezone.now",
        lambda: competition.ends_at + timedelta(seconds=1),
    )
    with pytest.raises(CompetitionServiceError, match="Review all short answers"):
        publish_competition_results(competition.pk, admin)
    assert not CompetitionResult.objects.filter(registration__competition=competition).exists()

    review_answer(answer.pk, Decimal("1.00"), admin)
    result = publish_competition_results(competition.pk, admin)[0]
    assert result.score == Decimal("1.00")
    assert result.passed is True


@pytest.mark.django_db
def test_public_pages_and_registration_api(competition_data, client):
    admin, _, _, competition = competition_data
    student = _approved_student(admin)

    page = client.get(reverse("competitions:list"))
    assert page.status_code == 200
    assert b"Math challenge" in page.content
    detail = client.get(reverse("competitions:detail", kwargs={"slug": competition.slug}))
    assert detail.status_code == 200

    api_client = APIClient()
    register_url = reverse("competitions_api:register", kwargs={"competition_id": competition.pk})
    assert api_client.post(register_url).status_code == 401
    api_client.force_authenticate(student)
    assert api_client.post(register_url).status_code == 201
    assert api_client.post(register_url).status_code == 200

    state_url = reverse("competitions_api:attempt-state", kwargs={"competition_id": competition.pk})
    state = api_client.get(state_url)
    assert state.status_code == 200
    assert state.data["can_start"] is False

    quiz_url = reverse("competitions_api:quiz", kwargs={"competition_id": competition.pk})
    assert api_client.get(quiz_url).status_code == 400
    now = timezone.now()
    competition.registration_deadline = now - timedelta(minutes=5)
    competition.starts_at = now - timedelta(minutes=1)
    competition.ends_at = now + timedelta(hours=1)
    competition.save(update_fields=["registration_deadline", "starts_at", "ends_at", "updated_at"])
    start_url = reverse("competitions_api:start-attempt", kwargs={"competition_id": competition.pk})
    assert api_client.post(start_url).status_code == 201
    quiz_detail = api_client.get(quiz_url)
    assert quiz_detail.status_code == 200
    assert "is_correct" not in quiz_detail.data["questions"][0]["choices"][0]
