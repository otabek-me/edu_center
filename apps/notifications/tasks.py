from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.notifications.models import Notification


class NotificationEmailError(Exception):
    pass


@shared_task(
    autoretry_for=(SMTPException, OSError, NotificationEmailError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def send_notification_email_task(notification_id):
    notification = Notification.objects.select_related("user").filter(pk=notification_id).first()
    if notification is None or notification.email_sent_at is not None:
        return False

    body = notification.message
    if notification.target_url:
        body = f"{body}\n\nEduCenter: {settings.DJANGO_SITE_URL}{notification.target_url}"
    sent_count = send_mail(
        subject=notification.title,
        message=body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[notification.user.email],
        fail_silently=False,
    )
    if sent_count != 1:
        raise NotificationEmailError("The email backend did not confirm notification delivery.")

    Notification.objects.filter(pk=notification.pk, email_sent_at__isnull=True).update(
        email_sent_at=timezone.now()
    )
    return True
