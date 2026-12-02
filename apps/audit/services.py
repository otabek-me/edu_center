from apps.audit.models import AuditEvent


def record_event(
    event_type,
    actor=None,
    target=None,
    details=None,
    remote_ip=None,
    user_agent="",
    email="",
):
    AuditEvent.objects.create(
        event_type=event_type,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        email=email or getattr(actor, "email", ""),
        remote_ip=remote_ip,
        user_agent=user_agent[:512],
        target_type=target._meta.label_lower if target is not None else "",
        target_id=str(target.pk) if target is not None and target.pk else "",
        details=details or {},
    )


def record_auth_event(event_type, request, user=None, email=""):
    metadata = request.META if request is not None else {}
    return record_event(
        event_type,
        actor=user,
        email=email,
        remote_ip=metadata.get("REMOTE_ADDR"),
        user_agent=metadata.get("HTTP_USER_AGENT", ""),
    )
