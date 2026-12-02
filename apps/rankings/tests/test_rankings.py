from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.rankings.models import Badge, PointTransaction, StudentBadge
from apps.students.services import review_application


@pytest.fixture
def ranking_students(db):
    admin = User.objects.create_user(
        "ranking-admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    students = []
    for email, full_name in (
        ("leader-one@example.com", "First Student"),
        ("leader-two@example.com", "Second Student"),
    ):
        user = User.objects.create_user(
            email,
            "safe-test-password",
            full_name=full_name,
            status=User.Status.ACTIVE,
        )
        students.append(review_application(user.student_profile.pk, admin, approved=True))
    return admin, students


@pytest.mark.django_db
def test_global_leaderboard_orders_approved_students_without_exposing_names_or_emails(
    ranking_students,
):
    _, students = ranking_students
    PointTransaction.objects.create(
        student=students[0],
        source_type=PointTransaction.SourceType.MANUAL_ADJUSTMENT,
        points=Decimal("3.50"),
    )
    PointTransaction.objects.create(
        student=students[1],
        source_type=PointTransaction.SourceType.MANUAL_ADJUSTMENT,
        points=Decimal("8.25"),
    )

    response = APIClient().get(reverse("rankings_api:leaderboard"))

    assert response.status_code == 200
    assert response.data == [
        {"rank": 1, "student_code": students[1].student_code, "points": "8.25"},
        {"rank": 2, "student_code": students[0].student_code, "points": "3.50"},
    ]
    assert "email" not in response.data[0]
    assert "name" not in response.data[0]


@pytest.mark.django_db
def test_student_dashboard_shows_earned_points_and_badges(ranking_students, client):
    admin, students = ranking_students
    student = students[0]
    badge = Badge.objects.create(
        name="First steps",
        slug="first-steps",
        description="Completed a first learning milestone.",
    )
    StudentBadge.objects.create(
        student=student,
        badge=badge,
        reason="Excellent start.",
        awarded_by=admin,
    )
    PointTransaction.objects.create(
        student=student,
        source_type=PointTransaction.SourceType.MANUAL_ADJUSTMENT,
        points=Decimal("5.00"),
    )
    client.force_login(student.user)

    response = client.get(reverse("students:dashboard"))

    assert response.status_code == 200
    assert response.context["points"] == Decimal("5.00")
    assert b"First steps" in response.content
