import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.common.models import TimeStampedModel


class PointTransaction(TimeStampedModel):
    class SourceType(models.TextChoices):
        QUIZ_ATTEMPT = "quiz_attempt", "Test urinishlari"
        COMPETITION_RESULT = "competition_result", "Musobaqa natijasi"
        MANUAL_ADJUSTMENT = "manual_adjustment", "Qo‘lda tuzatish"

    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.PROTECT,
        related_name="point_transactions",
    )
    source_type = models.CharField(max_length=24, choices=SourceType.choices)
    points = models.DecimalField(max_digits=12, decimal_places=2)
    quiz_attempt = models.OneToOneField(
        "quizzes.QuizAttempt",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="point_transaction",
    )
    competition_result = models.OneToOneField(
        "competitions.CompetitionResult",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="point_transaction",
    )
    adjustment_for_attempt = models.ForeignKey(
        "quizzes.QuizAttempt",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="point_adjustments",
    )
    note = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_point_transactions",
    )

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = (
            models.CheckConstraint(
                condition=Q(points__gt=0) | Q(points__lt=0),
                name="point_transaction_nonzero",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        source_type="quiz_attempt",
                        quiz_attempt__isnull=False,
                        competition_result__isnull=True,
                        adjustment_for_attempt__isnull=True,
                    )
                    | Q(
                        source_type="competition_result",
                        quiz_attempt__isnull=True,
                        competition_result__isnull=False,
                        adjustment_for_attempt__isnull=True,
                    )
                    | Q(
                        source_type="manual_adjustment",
                        quiz_attempt__isnull=True,
                        competition_result__isnull=True,
                    )
                ),
                name="point_transaction_source_valid",
            ),
        )

    def __str__(self):
        return f"{self.student}: {self.points} points"

    def clean(self):
        super().clean()
        if self.quiz_attempt_id and self.quiz_attempt.student_id != self.student_id:
            raise ValidationError({"student": "The student must own this quiz attempt."})
        if (
            self.competition_result_id
            and self.competition_result.registration.student_id != self.student_id
        ):
            raise ValidationError({"student": "The student must own this competition result."})
        if (
            self.adjustment_for_attempt_id
            and self.adjustment_for_attempt.student_id != self.student_id
        ):
            raise ValidationError({"student": "The student must own the adjusted quiz attempt."})

    def save(self, *args, **kwargs):
        if self.pk and PointTransaction.objects.filter(pk=self.pk).exists():
            raise ValidationError("Point transactions are immutable; create an adjustment instead.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Point transactions cannot be deleted.")


class Badge(TimeStampedModel):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class StudentBadge(TimeStampedModel):
    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.PROTECT,
        related_name="badges",
    )
    badge = models.ForeignKey(Badge, on_delete=models.PROTECT, related_name="awards")
    reason = models.CharField(max_length=500, blank=True)
    awarded_at = models.DateTimeField(default=timezone.now)
    awarded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="awarded_student_badges",
    )

    class Meta:
        ordering = ("-awarded_at", "-pk")
        constraints = (
            models.UniqueConstraint(fields=("student", "badge"), name="unique_student_badge"),
        )

    def __str__(self):
        return f"{self.student}: {self.badge}"


class Certificate(TimeStampedModel):
    competition_result = models.OneToOneField(
        "competitions.CompetitionResult",
        on_delete=models.PROTECT,
        related_name="certificate",
    )
    verification_code = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    issued_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-issued_at", "-pk")

    def __str__(self):
        return f"{self.competition_result.registration.student}: {self.verification_code}"
