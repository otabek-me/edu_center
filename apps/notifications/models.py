from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.models import TimeStampedModel


class Notification(TimeStampedModel):
    class Kind(models.TextChoices):
        APPLICATION_STATUS = "application_status", "Ariza holati"
        QUIZ_RESULT = "quiz_result", "Test natijasi"
        COMPETITION_REGISTRATION = "competition_registration", "Musobaqaga ro‘yxat"
        COMPETITION_RESULT = "competition_result", "Musobaqa natijasi"
        BADGE_AWARDED = "badge_awarded", "Nishon berildi"
        PAYMENT_STATUS = "payment_status", "To‘lov holati"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField(max_length=32, choices=Kind.choices)
    title = models.CharField(max_length=180)
    message = models.TextField()
    target_url = models.CharField(max_length=500, blank=True)
    dedupe_key = models.CharField(max_length=200)
    read_at = models.DateTimeField(null=True, blank=True)
    email_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = (
            models.UniqueConstraint(
                fields=("user", "dedupe_key"),
                name="unique_notification_dedupe_key",
            ),
        )
        indexes = (
            models.Index(
                fields=("user", "read_at", "-created_at"),
                name="notification_user_read_created",
            ),
        )

    def __str__(self):
        return f"{self.user}: {self.title}"

    def mark_read(self):
        if self.read_at is None:
            self.read_at = timezone.now()
            self.save(update_fields=("read_at", "updated_at"))
