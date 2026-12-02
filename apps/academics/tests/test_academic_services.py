from datetime import UTC, date, datetime, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.academics.models import (
    Attendance,
    Course,
    CourseCategory,
    Enrollment,
    Lesson,
    StudyGroup,
    TeacherProfile,
)
from apps.academics.services import EnrollmentError, enroll_student, record_attendance
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.students.services import review_application


@pytest.fixture
def academic_data():
    admin = User.objects.create_user(
        "admin@example.com",
        "safe-test-password",
        role=User.Role.ADMIN,
        status=User.Status.ACTIVE,
    )
    teacher_user = User.objects.create_user(
        "teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    teacher = TeacherProfile.objects.create(
        user=teacher_user,
        specialization="Mathematics",
        experience_years=5,
    )
    category = CourseCategory.objects.create(name="Mathematics", slug="mathematics")
    course = Course.objects.create(
        name="Algebra",
        slug="algebra",
        duration_weeks=12,
        price="1000000.00",
        category=category,
        status=Course.Status.PUBLISHED,
    )
    group = StudyGroup.objects.create(
        course=course,
        teacher=teacher,
        name="Algebra A",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=84),
        capacity=1,
        status=StudyGroup.Status.ACTIVE,
    )
    lesson = Lesson.objects.create(
        group=group,
        teacher=teacher,
        starts_at=datetime.now(UTC) + timedelta(days=1),
        ends_at=datetime.now(UTC) + timedelta(days=1, hours=2),
        topic="Linear equations",
    )
    return admin, teacher_user, teacher, course, group, lesson


@pytest.mark.django_db
def test_student_enrollment_requires_approval_and_respects_capacity(academic_data):
    admin, _, _, _, group, _ = academic_data
    first = User.objects.create_user("first@example.com", "safe-test-password")
    second = User.objects.create_user("second@example.com", "safe-test-password")
    first_profile = review_application(first.student_profile.pk, admin, approved=True)
    second_profile = review_application(second.student_profile.pk, admin, approved=True)

    enrollment = enroll_student(first_profile.pk, group.pk, admin)

    assert enrollment.status == Enrollment.Status.ACTIVE
    with pytest.raises(EnrollmentError, match="capacity"):
        enroll_student(second_profile.pk, group.pk, admin)


@pytest.mark.django_db
def test_student_cannot_enroll_themselves(academic_data):
    _, _, _, _, group, _ = academic_data
    student = User.objects.create_user("student@example.com", "safe-test-password")
    admin = User.objects.create_superuser("root@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)

    with pytest.raises(PermissionDenied):
        enroll_student(profile.pk, group.pk, student)


@pytest.mark.django_db
def test_teacher_records_attendance_only_for_assigned_group(academic_data):
    admin, teacher_user, _, _, group, lesson = academic_data
    student = User.objects.create_user("student@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)
    enroll_student(profile.pk, group.pk, admin)

    attendance = record_attendance(lesson.pk, profile.pk, Attendance.Status.PRESENT, teacher_user)

    assert attendance.status == Attendance.Status.PRESENT
    assert attendance.marked_by == teacher_user
    assert AuditEvent.objects.filter(
        event_type=AuditEvent.EventType.ATTENDANCE_MARKED,
        target_id=str(attendance.pk),
    ).exists()


@pytest.mark.django_db
def test_teacher_cannot_mark_attendance_for_another_teachers_lesson(academic_data):
    admin, _, _, _, group, lesson = academic_data
    other_user = User.objects.create_user(
        "other-teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
        status=User.Status.ACTIVE,
    )
    student = User.objects.create_user("student@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)
    enroll_student(profile.pk, group.pk, admin)

    with pytest.raises(PermissionDenied):
        record_attendance(lesson.pk, profile.pk, Attendance.Status.ABSENT, other_user)


@pytest.mark.django_db
def test_lesson_rejects_student_outside_group():
    admin = User.objects.create_superuser("root@example.com", "safe-test-password")
    teacher_user = User.objects.create_user(
        "teacher@example.com",
        "safe-test-password",
        role=User.Role.TEACHER,
    )
    teacher = TeacherProfile.objects.create(user=teacher_user, specialization="Science")
    category = CourseCategory.objects.create(name="Science", slug="science")
    course = Course.objects.create(
        name="Physics",
        slug="physics",
        duration_weeks=10,
        price="0.00",
        category=category,
    )
    group = StudyGroup.objects.create(
        course=course,
        teacher=teacher,
        name="Physics A",
        start_date=date.today(),
        end_date=date.today() + timedelta(days=70),
        capacity=5,
    )
    lesson = Lesson.objects.create(
        group=group,
        teacher=teacher,
        starts_at=datetime.now(UTC) + timedelta(days=1),
        ends_at=datetime.now(UTC) + timedelta(days=1, hours=1),
        topic="Motion",
    )
    student = User.objects.create_user("student@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)

    with pytest.raises(ValidationError, match="not enrolled"):
        record_attendance(lesson.pk, profile.pk, Attendance.Status.ABSENT, teacher_user)


@pytest.mark.django_db
def test_teacher_admin_list_is_scoped_to_own_students(client, academic_data):
    admin, teacher_user, _, _, group, _ = academic_data
    teacher_user.is_staff = True
    teacher_user.save(update_fields=["is_staff", "updated_at"])
    assigned_student = User.objects.create_user("assigned@example.com", "safe-test-password")
    other_student = User.objects.create_user("other@example.com", "safe-test-password")
    assigned_profile = review_application(assigned_student.student_profile.pk, admin, approved=True)
    review_application(other_student.student_profile.pk, admin, approved=True)
    enroll_student(assigned_profile.pk, group.pk, admin)
    client.force_login(teacher_user)

    response = client.get("/admin/students/studentprofile/")

    assert response.status_code == 200
    assert b"assigned@example.com" in response.content
    assert b"other@example.com" not in response.content


@pytest.mark.django_db
def test_assigned_teacher_can_open_attendance_form(client, academic_data):
    _, teacher_user, _, _, _, _ = academic_data
    teacher_user.is_staff = True
    teacher_user.save(update_fields=["is_staff", "updated_at"])
    client.force_login(teacher_user)

    response = client.get("/admin/academics/attendance/add/")

    assert response.status_code == 200


@pytest.mark.django_db
def test_admin_enrollment_form_uses_capacity_checked_service(client, academic_data):
    admin, _, _, _, group, _ = academic_data
    admin.is_staff = True
    admin.save(update_fields=["is_staff", "updated_at"])
    student = User.objects.create_user("enroll@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)
    client.force_login(admin)

    response = client.post(
        "/admin/academics/enrollment/add/",
        {
            "student": profile.pk,
            "group": group.pk,
            "payment_status": Enrollment.PaymentStatus.UNPAID,
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    assert Enrollment.objects.filter(student=profile, group=group).count() == 1


@pytest.mark.django_db
def test_teacher_attendance_form_uses_authorized_service(client, academic_data):
    admin, teacher_user, _, _, group, lesson = academic_data
    teacher_user.is_staff = True
    teacher_user.save(update_fields=["is_staff", "updated_at"])
    student = User.objects.create_user("attendance@example.com", "safe-test-password")
    profile = review_application(student.student_profile.pk, admin, approved=True)
    enroll_student(profile.pk, group.pk, admin)
    client.force_login(teacher_user)

    response = client.post(
        "/admin/academics/attendance/add/",
        {
            "lesson": lesson.pk,
            "student": profile.pk,
            "status": Attendance.Status.PRESENT,
            "note": "",
            "_save": "Save",
        },
    )

    assert response.status_code == 302
    attendance = Attendance.objects.get(lesson=lesson, student=profile)
    assert attendance.marked_by == teacher_user
