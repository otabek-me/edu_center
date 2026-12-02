import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.notifications.models import Notification
from apps.students.models import StudentProfile
from apps.students.services import StudentApplicationError, review_application

User = get_user_model()


@pytest.mark.django_db
def test_student_signup_creates_pending_profile():
    user = User.objects.create_user("new@example.com", "safe-test-password")

    profile = StudentProfile.objects.get(user=user)
    assert profile.application_status == StudentProfile.ApplicationStatus.PENDING
    assert profile.student_code is None


@pytest.mark.django_db
def test_admin_approval_activates_student_and_assigns_code():
    reviewer = User.objects.create_user(
        "admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    student = User.objects.create_user("student@example.com", "safe-test-password")

    profile = review_application(student.student_profile.pk, reviewer, approved=True)
    student.refresh_from_db()

    assert profile.application_status == StudentProfile.ApplicationStatus.APPROVED
    assert profile.student_code.startswith("EC")
    assert student.status == User.Status.ACTIVE
    assert profile.reviewed_by == reviewer
    assert profile.reviewed_at is not None
    assert (
        Notification.objects.filter(
            user=student,
            kind=Notification.Kind.APPLICATION_STATUS,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_student_cannot_review_application():
    student_reviewer = User.objects.create_user("student@example.com", "safe-test-password")
    applicant = User.objects.create_user("applicant@example.com", "safe-test-password")

    with pytest.raises(StudentApplicationError, match="administrator"):
        review_application(applicant.student_profile.pk, student_reviewer, approved=True)


@pytest.mark.django_db
def test_rejected_application_disables_account():
    reviewer = User.objects.create_superuser("root@example.com", "safe-test-password")
    student = User.objects.create_user("student@example.com", "safe-test-password")

    profile = review_application(student.student_profile.pk, reviewer, approved=False)
    student.refresh_from_db()

    assert profile.application_status == StudentProfile.ApplicationStatus.REJECTED
    assert not student.is_active
    assert student.status == User.Status.REJECTED


@pytest.mark.django_db
def test_application_cannot_be_reviewed_twice():
    reviewer = User.objects.create_superuser("root@example.com", "safe-test-password")
    student = User.objects.create_user("student@example.com", "safe-test-password")
    review_application(student.student_profile.pk, reviewer, approved=True)

    with pytest.raises(StudentApplicationError, match="Only pending"):
        review_application(student.student_profile.pk, reviewer, approved=False)


@pytest.mark.django_db
def test_student_api_rejects_pending_application():
    student = User.objects.create_user("pending@example.com", "safe-test-password")
    client = APIClient()
    client.force_authenticate(student)

    response = client.get("/api/v1/students/me/")

    assert response.status_code == 403


@pytest.mark.django_db
def test_student_api_returns_only_authenticated_students_profile():
    reviewer = User.objects.create_superuser("root@example.com", "safe-test-password")
    student = User.objects.create_user("approved@example.com", "safe-test-password")
    review_application(student.student_profile.pk, reviewer, approved=True)
    student.refresh_from_db()
    client = APIClient()
    client.force_authenticate(student)

    response = client.get("/api/v1/students/me/")

    assert response.status_code == 200
    assert response.data["email"] == student.email
    assert response.data["student_code"] == student.student_profile.student_code
