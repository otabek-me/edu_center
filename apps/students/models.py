from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class StudentProfile(TimeStampedModel):
    class ApplicationStatus(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        APPROVED = "approved", "Tasdiqlangan"
        REJECTED = "rejected", "Rad etilgan"
        ARCHIVED = "archived", "Arxivlangan"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    student_code = models.CharField(max_length=20, unique=True, null=True, blank=True)
    parent_name = models.CharField(max_length=180, blank=True)
    parent_phone = models.CharField(max_length=20, blank=True)
    application_status = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.PENDING,
        db_index=True,
    )
    application_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_student_applications",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = (models.Index(fields=["application_status", "created_at"]),)

    def __str__(self):
        return self.student_code or self.user.full_name or self.user.email
