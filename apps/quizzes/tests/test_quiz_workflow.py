from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from rest_framework.test import APIClient

from apps.academics.models import (
    Course,
    CourseCategory,
    StudyGroup,
    TeacherProfile,
)
from apps.academics.services import enroll_student
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.notifications.models import Notification
from apps.quizzes.models import (
    Answer,
    Choice,
    Question,
    Quiz,
    QuizAttempt,
    VersionChoice,
)
from apps.quizzes.services import (
    QuizServiceError,
    publish_quiz,
    review_answer,
    save_answer,
    start_attempt,
    submit_attempt,
)
from apps.rankings.models import PointTransaction
from apps.students.services import review_application


@pytest.fixture
def quiz_data():
    admin = User.objects.create_user(
        "quiz-admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    quiz = Quiz.objects.create(
        title="Algebra basics",
        slug="algebra-basics",
        duration_seconds=300,
        attempt_limit=2,
    )
    question = Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SINGLE_CHOICE,
        prompt="What is 2 + 2?",
        explanation="Add the two values.",
        points="2.00",
        position=1,
    )
    correct_choice = Choice.objects.create(
        question=question,
        text="4",
        is_correct=True,
        position=1,
    )
    Choice.objects.create(question=question, text="5", position=2)
    return admin, quiz, question, correct_choice


@pytest.fixture
def approved_student(quiz_data):
    admin, _, _, _ = quiz_data
    user = User.objects.create_user(
        "quiz-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    review_application(user.student_profile.pk, admin, approved=True)
    return user


@pytest.mark.django_db
def test_publishing_creates_immutable_version_and_audit_event(quiz_data):
    admin, quiz, question, correct_choice = quiz_data

    version_one = publish_quiz(quiz.pk, admin)
    question.prompt = "Changed draft prompt"
    question.save()
    correct_choice.text = "Four"
    correct_choice.save()
    version_two = publish_quiz(quiz.pk, admin)

    assert version_one.version_number == 1
    assert version_two.version_number == 2
    assert version_one.questions.get().prompt == "What is 2 + 2?"
    assert version_one.questions.get().choices.get(is_correct=True).text == "4"
    assert AuditEvent.objects.filter(event_type=AuditEvent.EventType.QUIZ_PUBLISHED).count() == 2


@pytest.mark.django_db
def test_admin_action_publishes_selected_quiz(quiz_data, client):
    admin, quiz, _, _ = quiz_data
    admin.is_staff = True
    admin.save(update_fields=["is_staff", "updated_at"])
    client.force_login(admin)

    response = client.post(
        "/admin/quizzes/quiz/",
        {
            "action": "publish_selected_quizzes",
            "_selected_action": [str(quiz.pk)],
        },
    )

    assert response.status_code == 302
    assert quiz.versions.count() == 1


@pytest.mark.django_db
def test_approved_student_can_open_quiz_page(quiz_data, approved_student, client):
    admin, quiz, _, _ = quiz_data
    publish_quiz(quiz.pk, admin)
    client.force_login(approved_student)

    response = client.get(f"/quizzes/{quiz.pk}/")

    assert response.status_code == 200
    assert b"Testni boshlash" in response.content


@pytest.mark.django_db
def test_quiz_cannot_be_published_without_valid_answer_choices(quiz_data):
    admin, quiz, _, _ = quiz_data
    quiz.questions.all().delete()
    question = Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SINGLE_CHOICE,
        prompt="Unanswerable",
        points="1.00",
        position=1,
    )
    Choice.objects.create(question=question, text="Option A", position=1)
    Choice.objects.create(question=question, text="Option B", position=2)

    with pytest.raises(QuizServiceError, match="correct choice"):
        publish_quiz(quiz.pk, admin)

    assert quiz.versions.count() == 0


@pytest.mark.django_db
def test_student_api_hides_answer_key_and_scores_own_attempt(quiz_data, approved_student):
    admin, quiz, _, _ = quiz_data
    publish_quiz(quiz.pk, admin)
    client = APIClient()
    client.force_authenticate(approved_student)

    detail = client.get(f"/api/v1/quizzes/{quiz.pk}/")
    assert detail.status_code == 200
    assert "is_correct" not in detail.data["questions"][0]["choices"][0]
    initial_state = client.get(f"/api/v1/quizzes/{quiz.pk}/attempts/").data
    assert initial_state["latest_attempt"] is None
    assert initial_state["can_start"] is True

    started = client.post(f"/api/v1/quizzes/{quiz.pk}/attempts/")
    assert started.status_code == 201
    attempt_id = started.data["id"]
    retried = client.post(f"/api/v1/quizzes/{quiz.pk}/attempts/")
    assert retried.data["id"] == attempt_id
    active_state = client.get(f"/api/v1/quizzes/{quiz.pk}/attempts/").data
    assert active_state["latest_attempt"]["status"] == QuizAttempt.Status.IN_PROGRESS
    version_question = quiz.versions.first().questions.get()
    question_id = version_question.pk
    version_correct_choice = version_question.choices.get(is_correct=True)
    answer_response = client.put(
        f"/api/v1/quizzes/attempts/{attempt_id}/answers/",
        {
            "question_id": question_id,
            "selected_choice_ids": [VersionChoice.objects.get(text="4").pk],
        },
        format="json",
    )
    assert answer_response.status_code == 200
    assert "is_correct" not in answer_response.data
    saved = client.get(f"/api/v1/quizzes/attempts/{attempt_id}/answers/")
    assert saved.data[0]["selected_choice_ids"] == [version_correct_choice.pk]

    submitted = client.post(f"/api/v1/quizzes/attempts/{attempt_id}/submit/")
    assert submitted.status_code == 200
    assert submitted.data["status"] == QuizAttempt.Status.SUBMITTED
    assert submitted.data["score"] == "2.00"
    assert PointTransaction.objects.filter(quiz_attempt_id=attempt_id).get().points == Decimal(
        "2.00"
    )
    client.post(f"/api/v1/quizzes/attempts/{attempt_id}/submit/")
    assert PointTransaction.objects.filter(quiz_attempt_id=attempt_id).count() == 1
    assert (
        Notification.objects.filter(
            user=approved_student,
            kind=Notification.Kind.QUIZ_RESULT,
        ).count()
        == 1
    )
    completed_state = client.get(f"/api/v1/quizzes/{quiz.pk}/attempts/").data
    assert completed_state["latest_attempt"]["status"] == QuizAttempt.Status.SUBMITTED
    assert completed_state["can_start"] is True

    result = client.get(f"/api/v1/quizzes/attempts/{attempt_id}/result/")
    assert result.status_code == 200
    assert result.data["answers"][0]["correct_choice_ids"] == [version_correct_choice.pk]

    stranger = User.objects.create_user(
        "quiz-stranger@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    review_application(stranger.student_profile.pk, admin, approved=True)
    client.force_authenticate(stranger)
    assert client.get(f"/api/v1/quizzes/attempts/{attempt_id}/result/").status_code == 404


@pytest.mark.django_db
def test_attempt_limit_applies_across_republished_versions(quiz_data, approved_student):
    admin, quiz, question, _ = quiz_data
    quiz.attempt_limit = 1
    quiz.save()
    version_one = publish_quiz(quiz.pk, admin)
    attempt = start_attempt(quiz.pk, approved_student)
    now = timezone.now()
    attempt.started_at = now - timedelta(seconds=2)
    attempt.deadline_at = now - timedelta(seconds=1)
    attempt.save(update_fields=["started_at", "deadline_at", "updated_at"])
    submit_attempt(attempt.pk, approved_student)

    question.prompt = "A revised prompt"
    question.save()
    publish_quiz(quiz.pk, admin)

    with pytest.raises(QuizServiceError, match="attempt limit"):
        start_attempt(quiz.pk, approved_student)
    assert version_one.attempt_limit == 1


@pytest.mark.django_db
def test_expired_answer_request_closes_attempt_without_saving_answer(quiz_data, approved_student):
    admin, quiz, _, correct_choice = quiz_data
    version = publish_quiz(quiz.pk, admin)
    attempt = start_attempt(quiz.pk, approved_student)
    now = timezone.now()
    attempt.started_at = now - timedelta(seconds=2)
    attempt.deadline_at = now - timedelta(seconds=1)
    attempt.save(update_fields=["started_at", "deadline_at", "updated_at"])
    question = version.questions.get()
    choice = question.choices.get(text=correct_choice.text)

    result = save_answer(attempt.pk, question.pk, [choice.pk], "", approved_student)

    attempt.refresh_from_db()
    assert result is None
    assert attempt.status == QuizAttempt.Status.EXPIRED
    assert not Answer.objects.filter(attempt=attempt).exists()


@pytest.mark.django_db
def test_course_quizzes_are_visible_only_to_enrolled_students(quiz_data, approved_student):
    admin, quiz, _, _ = quiz_data
    category = CourseCategory.objects.create(name="Science", slug="science")
    course = Course.objects.create(
        name="Physics",
        slug="physics",
        duration_weeks=8,
        price="0.00",
        category=category,
        status=Course.Status.PUBLISHED,
    )
    teacher_user = User.objects.create_user(
        "physics-teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    teacher = TeacherProfile.objects.create(user=teacher_user, specialization="Physics")
    group = StudyGroup.objects.create(
        course=course,
        teacher=teacher,
        name="Physics A",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=56),
        capacity=10,
        status=StudyGroup.Status.ACTIVE,
    )
    quiz.course = course
    quiz.save(update_fields=["course", "updated_at"])
    publish_quiz(quiz.pk, admin)
    client = APIClient()
    client.force_authenticate(approved_student)

    assert client.get("/api/v1/quizzes/").data == []
    enroll_student(approved_student.student_profile.pk, group.pk, admin)

    assert len(client.get("/api/v1/quizzes/").data) == 1
    assert client.post(f"/api/v1/quizzes/{quiz.pk}/attempts/").status_code == 201


@pytest.mark.django_db
def test_short_answers_are_flagged_for_manual_review(quiz_data, approved_student):
    admin, quiz, _, _ = quiz_data
    quiz.questions.all().delete()
    Question.objects.create(
        quiz=quiz,
        question_type=Question.Type.SHORT_ANSWER,
        prompt="Explain the method.",
        points="3.00",
        position=1,
    )
    version = publish_quiz(quiz.pk, admin)
    attempt = start_attempt(quiz.pk, approved_student)
    version_question = version.questions.get()

    answer = save_answer(
        attempt.pk, version_question.pk, [], "Show your reasoning.", approved_student
    )
    attempt = submit_attempt(attempt.pk, approved_student)

    answer.refresh_from_db()
    assert attempt.needs_review is True
    assert attempt.score == 0
    assert attempt.max_score == 3
    assert answer.is_correct is None
    assert not PointTransaction.objects.filter(student=approved_student.student_profile).exists()
    assert not Notification.objects.filter(
        user=approved_student,
        kind=Notification.Kind.QUIZ_RESULT,
    ).exists()

    with pytest.raises(PermissionDenied):
        review_answer(answer.pk, Decimal("2.00"), approved_student)

    review_answer(answer.pk, Decimal("2.00"), admin, "Good explanation.")
    attempt.refresh_from_db()
    answer.refresh_from_db()
    assert attempt.needs_review is False
    assert attempt.score == Decimal("2.00")
    assert (
        Notification.objects.filter(
            user=approved_student,
            kind=Notification.Kind.QUIZ_RESULT,
        ).count()
        == 1
    )
    assert PointTransaction.objects.filter(quiz_attempt=attempt).get().points == Decimal("2.00")
    assert answer.reviewed_by == admin
    assert AuditEvent.objects.filter(
        event_type=AuditEvent.EventType.QUIZ_ANSWER_REVIEWED,
        target_id=str(answer.pk),
    ).exists()

    review_answer(answer.pk, Decimal("1.00"), admin, "Updated score.")
    attempt.refresh_from_db()
    assert attempt.score == Decimal("1.00")
    assert PointTransaction.objects.filter(quiz_attempt=attempt).get().points == Decimal("2.00")
    assert PointTransaction.objects.filter(adjustment_for_attempt=attempt).get().points == Decimal(
        "-1.00"
    )
