from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.academics.models import Course, CourseCategory, StudyGroup, TeacherProfile
from apps.accounts.models import User
from apps.students.models import StudentProfile


@pytest.mark.django_db
def test_staff_dashboard_shows_operational_metrics_and_admin_sections(client):
    staff = User.objects.create_superuser("dashboard-admin@example.com", "safe-test-password")
    pending_student = User.objects.create_user(
        "dashboard-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    assert StudentProfile.objects.filter(
        user=pending_student,
        application_status=StudentProfile.ApplicationStatus.PENDING,
    ).exists()

    client.force_login(staff)
    response = client.get(reverse("dashboard:home"))

    assert response.status_code == 200
    application_metric = next(
        card
        for card in response.context["metric_cards"]
        if card["label"] == "Kutilayotgan arizalar"
    )
    assert application_metric["value"] == 1
    assert application_metric["url"] == reverse("panel:students")
    assert "Boshqaruv bo‘limlari" in response.content.decode()


@pytest.mark.django_db
def test_teacher_dashboard_only_shows_own_groups(client):
    teacher = User.objects.create_user(
        "dashboard-teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    other_teacher = User.objects.create_user(
        "other-dashboard-teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    teacher_profile = TeacherProfile.objects.create(
        user=teacher,
        specialization="Mathematics",
    )
    other_profile = TeacherProfile.objects.create(
        user=other_teacher,
        specialization="Physics",
    )
    category = CourseCategory.objects.create(name="Dashboard math", slug="dashboard-math")
    course = Course.objects.create(
        name="Dashboard course",
        slug="dashboard-course",
        duration_weeks=4,
        price="100.00",
        category=category,
    )
    today = timezone.localdate()
    StudyGroup.objects.create(
        course=course,
        teacher=teacher_profile,
        name="My group",
        start_date=today,
        end_date=today + timedelta(days=28),
        capacity=10,
    )
    StudyGroup.objects.create(
        course=course,
        teacher=other_profile,
        name="Private other group",
        start_date=today,
        end_date=today + timedelta(days=28),
        capacity=10,
    )

    client.force_login(teacher)
    response = client.get(reverse("dashboard:home"))

    assert response.status_code == 200
    assert "My group" in response.content.decode()
    assert "Private other group" not in response.content.decode()


@pytest.mark.django_db
def test_student_dashboard_link_redirects_to_student_cabinet(client):
    student = User.objects.create_user(
        "dashboard-redirect-student@example.com",
        "safe-test-password",
        status=User.Status.ACTIVE,
    )
    client.force_login(student)

    response = client.get(reverse("dashboard:home"))

    assert response.status_code == 302
    assert response.url == reverse("students:dashboard")


@pytest.mark.django_db
def test_custom_panel_course_routes_work_without_django_admin(client):
    staff = User.objects.create_superuser("panel-admin@example.com", "safe-test-password")
    category = CourseCategory.objects.create(name="Panel category", slug="panel-category")
    Course.objects.create(
        name="Panel course",
        slug="panel-course",
        duration_weeks=8,
        price="250000",
        category=category,
    )
    client.force_login(staff)

    response = client.get(reverse("panel:courses"))

    assert response.status_code == 200
    assert b"Panel course" in response.content
    assert b"/admin/" not in response.content


@pytest.mark.django_db
def test_admin_cannot_open_superadmin_admin_list(client):
    admin = User.objects.create_user(
        "center-admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
        is_staff=True,
    )
    client.force_login(admin)

    response = client.get(reverse("panel:admins"))

    assert response.status_code == 403
