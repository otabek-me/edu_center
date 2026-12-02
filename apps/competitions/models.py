from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.common.models import TimeStampedModel


class Competition(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Qoralama"
        PUBLISHED = "published", "Nashr etilgan"
        ARCHIVED = "archived", "Arxivlangan"

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=120, blank=True)
    rules = models.TextField(blank=True)
    quiz_version = models.ForeignKey(
        "quizzes.QuizVersion",
        on_delete=models.PROTECT,
        related_name="competitions",
    )
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField(db_index=True)
    registration_deadline = models.DateTimeField(db_index=True)
    max_participants = models.PositiveIntegerField(null=True, blank=True)
    entry_fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(0)],
    )
    allow_multiple_attempts = models.BooleanField(default=False)
    time_limit_seconds = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)]
    )
    passing_score = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    leaderboard_enabled = models.BooleanField(default=True)
    certificates_enabled = models.BooleanField(default=False)
    results_published_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_competitions",
    )

    class Meta:
        ordering = ("starts_at", "title")
        constraints = (
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")),
                name="competition_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(registration_deadline__lte=models.F("starts_at")),
                name="competition_registration_before_start",
            ),
            models.CheckConstraint(
                condition=Q(max_participants__isnull=True) | Q(max_participants__gte=1),
                name="competition_capacity_positive",
            ),
            models.CheckConstraint(
                condition=Q(time_limit_seconds__isnull=True) | Q(time_limit_seconds__gte=1),
                name="competition_time_limit_positive",
            ),
            models.CheckConstraint(
                condition=Q(passing_score__isnull=True) | Q(passing_score__gte=0),
                name="competition_passing_score_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(entry_fee__gte=0), name="competition_fee_non_negative"
            ),
        )

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "Competition end must be after its start."})
        if (
            self.registration_deadline
            and self.starts_at
            and self.registration_deadline > self.starts_at
        ):
            raise ValidationError(
                {"registration_deadline": "Registration must close before the competition starts."}
            )
        if self.quiz_version_id and self.quiz_version.published_at > timezone.now():
            raise ValidationError({"quiz_version": "Select a published quiz version."})
        if self.passing_score is not None and self.quiz_version_id:
            maximum_score = self.quiz_version.questions.aggregate(total=models.Sum("points"))[
                "total"
            ]
            if maximum_score is not None and self.passing_score > maximum_score:
                raise ValidationError(
                    {"passing_score": "Passing score cannot exceed the quiz's maximum score."}
                )


class CompetitionRegistration(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment", "To‘lov kutilmoqda"
        REGISTERED = "registered", "Ro‘yxatdan o‘tgan"
        WITHDRAWN = "withdrawn", "Chiqib ketgan"
        DISQUALIFIED = "disqualified", "Ishtirokdan chetlashtirilgan"

    competition = models.ForeignKey(
        Competition, on_delete=models.PROTECT, related_name="registrations"
    )
    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.PROTECT,
        related_name="competition_registrations",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.REGISTERED, db_index=True
    )
    registered_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("registered_at", "pk")
        constraints = (
            models.UniqueConstraint(
                fields=["competition", "student"], name="unique_competition_registration"
            ),
        )

    def __str__(self):
        return f"{self.student} — {self.competition}"


class CompetitionResult(TimeStampedModel):
    registration = models.OneToOneField(
        CompetitionRegistration, on_delete=models.PROTECT, related_name="result"
    )
    attempt = models.OneToOneField(
        "quizzes.QuizAttempt", on_delete=models.PROTECT, related_name="competition_result"
    )
    score = models.DecimalField(max_digits=10, decimal_places=2)
    max_score = models.DecimalField(max_digits=10, decimal_places=2)
    elapsed_seconds = models.PositiveIntegerField()
    passed = models.BooleanField(default=False)
    rank = models.PositiveIntegerField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ("rank", "pk")
        constraints = (
            models.CheckConstraint(
                condition=Q(score__gte=0)
                & Q(max_score__gte=0)
                & Q(score__lte=models.F("max_score")),
                name="competition_result_score_in_range",
            ),
            models.CheckConstraint(
                condition=Q(rank__isnull=True) | Q(rank__gte=1),
                name="competition_result_rank_positive",
            ),
        )

    def __str__(self):
        return f"{self.registration.competition}: {self.registration.student} ({self.score})"

    def clean(self):
        super().clean()
        if (
            self.attempt_id
            and self.registration_id
            and self.attempt.competition_registration_id != self.registration_id
        ):
            raise ValidationError({"attempt": "The attempt must belong to this registration."})
