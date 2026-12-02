from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from apps.audit.models import AuditEvent
from apps.audit.services import record_auth_event


@receiver(user_logged_in)
def record_login_success(sender, request, user, **kwargs):
    record_auth_event(AuditEvent.EventType.LOGIN_SUCCESS, request, user=user)


@receiver(user_logged_out)
def record_logout(sender, request, user, **kwargs):
    record_auth_event(AuditEvent.EventType.LOGOUT, request, user=user)


@receiver(user_login_failed)
def record_login_failure(sender, credentials, request, **kwargs):
    email = credentials.get("email", "")
    record_auth_event(
        AuditEvent.EventType.LOGIN_FAILURE,
        request,
        email=email[:254] if isinstance(email, str) else "",
    )
