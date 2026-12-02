import secrets
from datetime import date

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.notifications.services import notify_application_status
from apps.students.models import StudentProfile


class StudentApplicationError(Exception):
    pass


def _new_student_code():
    return f"EC{date.today():%y}{secrets.token_hex(3).upper()}"


@transaction.atomic
def review_application(profile_id, reviewer, approved, note=""):
    profile = StudentProfile.objects.select_for_update().select_related("user").get(pk=profile_id)
    if profile.application_status != StudentProfile.ApplicationStatus.PENDING:
        raise StudentApplicationError("Only pending student applications can be reviewed.")
    if reviewer.role not in {User.Role.ADMIN, User.Role.SUPERADMIN} and not reviewer.is_superuser:
        raise StudentApplicationError("Only an administrator can review student applications.")

    profile.reviewed_by = reviewer
    profile.reviewed_at = timezone.now()
    profile.application_note = note.strip()
    if approved:
        if not profile.user.is_active:
            raise StudentApplicationError("An inactive account cannot be approved.")
        for _ in range(5):
            profile.student_code = _new_student_code()
            try:
                with transaction.atomic():
                    profile.application_status = StudentProfile.ApplicationStatus.APPROVED
                    profile.save(
                        update_fields=[
                            "student_code",
                            "application_status",
                            "application_note",
                            "reviewed_by",
                            "reviewed_at",
                            "updated_at",
                        ]
                    )
                break
            except IntegrityError:
                profile.student_code = None
        else:
            raise StudentApplicationError("Could not allocate a unique student code.")
        profile.user.status = User.Status.ACTIVE
        profile.user.save(update_fields=["status", "updated_at"])
        record_event(
            AuditEvent.EventType.STUDENT_APPROVED,
            actor=reviewer,
            target=profile,
            details={"student_code": profile.student_code},
        )
        notify_application_status(profile, approved=True)
        return profile

    profile.application_status = StudentProfile.ApplicationStatus.REJECTED
    profile.save(
        update_fields=[
            "application_status",
            "application_note",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )
    profile.user.status = User.Status.REJECTED
    profile.user.is_active = False
    profile.user.save(update_fields=["status", "is_active", "updated_at"])
    record_event(AuditEvent.EventType.STUDENT_REJECTED, actor=reviewer, target=profile)
    notify_application_status(profile, approved=False)
    return profile
