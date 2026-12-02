from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction

from apps.academics.models import Attendance, Enrollment, Lesson, StudyGroup
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.students.models import StudentProfile


class EnrollmentError(Exception):
    pass


@transaction.atomic
def enroll_student(student_id, group_id, actor):
    group = StudyGroup.objects.select_for_update().select_related("course").get(pk=group_id)
    student = StudentProfile.objects.select_related("user").get(pk=student_id)
    if actor.role not in {User.Role.ADMIN, User.Role.SUPERADMIN} and not actor.is_superuser:
        raise PermissionDenied("Only an administrator can enroll a student.")
    if student.application_status != StudentProfile.ApplicationStatus.APPROVED:
        raise EnrollmentError("Only approved students can be enrolled.")
    if group.status not in {StudyGroup.Status.PLANNED, StudyGroup.Status.ACTIVE}:
        raise EnrollmentError("Students cannot join this group in its current state.")
    if not group.is_active or not group.course.is_active:
        raise EnrollmentError("The group or course is inactive.")
    if (
        Enrollment.objects.filter(
            group=group, status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.PENDING)
        ).count()
        >= group.capacity
    ):
        raise EnrollmentError("The group has reached its capacity.")
    try:
        with transaction.atomic():
            enrollment = Enrollment.objects.create(
                student=student,
                course=group.course,
                group=group,
                status=Enrollment.Status.ACTIVE,
            )
            record_event(
                AuditEvent.EventType.STUDENT_ENROLLED,
                actor=actor,
                target=enrollment,
                details={"group_id": group.pk, "course_id": group.course_id},
            )
            return enrollment
    except IntegrityError as error:
        raise EnrollmentError("Student is already enrolled in this group.") from error


@transaction.atomic
def record_attendance(lesson_id, student_id, status, actor, note=""):
    lesson = (
        Lesson.objects.select_for_update()
        .select_related("group", "teacher__user")
        .get(pk=lesson_id)
    )
    if actor.role == User.Role.TEACHER:
        if lesson.teacher.user_id != actor.pk:
            raise PermissionDenied("Teachers may only mark attendance for their own groups.")
    elif actor.role not in {User.Role.ADMIN, User.Role.SUPERADMIN} and not actor.is_superuser:
        raise PermissionDenied("Only the assigned teacher or an administrator can mark attendance.")

    attendance = Attendance(
        lesson=lesson,
        student_id=student_id,
        status=status,
        note=note.strip(),
        marked_by=actor,
    )
    attendance.full_clean()
    try:
        with transaction.atomic():
            attendance = Attendance.objects.create(
                lesson=lesson,
                student_id=student_id,
                status=status,
                note=note.strip(),
                marked_by=actor,
            )
            record_event(
                AuditEvent.EventType.ATTENDANCE_MARKED,
                actor=actor,
                target=attendance,
                details={"status": status, "lesson_id": lesson.pk},
            )
            return attendance
    except IntegrityError as error:
        raise ValidationError("Attendance has already been recorded for this lesson.") from error
