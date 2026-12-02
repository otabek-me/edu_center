import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel
from apps.quizzes.file_validation import validate_quiz_import_file


def quiz_import_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f"quiz-imports/{uuid.uuid4().hex}{extension}"


class Quiz(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Qoralama"
        PUBLISHED = "published", "Nashr etilgan"
        ARCHIVED = "archived", "Arxivlangan"

    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    course = models.ForeignKey(
        "academics.Course",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="quizzes",
    )
    duration_seconds = models.PositiveIntegerField(
        default=1800, validators=[MinValueValidator(1), MaxValueValidator(14400)]
    )
    attempt_limit = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_quizzes",
    )

    class Meta:
        ordering = ("title",)
        indexes = (models.Index(fields=["status", "is_active"]),)
        constraints = (
            models.CheckConstraint(
                condition=Q(duration_seconds__gte=1), name="quiz_duration_positive"
            ),
            models.CheckConstraint(
                condition=Q(attempt_limit__gte=1), name="quiz_attempt_limit_positive"
            ),
        )

    def __str__(self):
        return self.title


class QuizVersion(TimeStampedModel):
    quiz = models.ForeignKey(Quiz, on_delete=models.PROTECT, related_name="versions")
    version_number = models.PositiveSmallIntegerField()
    instructions = models.TextField(blank=True)
    duration_seconds = models.PositiveIntegerField()
    attempt_limit = models.PositiveSmallIntegerField()
    published_at = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ("-version_number",)
        constraints = (
            models.UniqueConstraint(fields=["quiz", "version_number"], name="unique_quiz_version"),
            models.CheckConstraint(
                condition=Q(version_number__gte=1), name="quiz_version_positive"
            ),
            models.CheckConstraint(
                condition=Q(duration_seconds__gte=1), name="quiz_version_duration_positive"
            ),
            models.CheckConstraint(
                condition=Q(attempt_limit__gte=1), name="quiz_version_attempt_limit_positive"
            ),
        )

    def __str__(self):
        return f"{self.quiz} v{self.version_number}"

    def save(self, *args, **kwargs):
        if self.pk and QuizVersion.objects.filter(pk=self.pk).exists():
            raise ValidationError("Published quiz versions are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self.published_at:
            raise ValidationError("Published quiz versions cannot be deleted.")
        return super().delete(*args, **kwargs)


class Question(TimeStampedModel):
    class Type(models.TextChoices):
        SINGLE_CHOICE = "single_choice", "Bir to‘g‘ri javob"
        MULTIPLE_CHOICE = "multiple_choice", "Bir nechta to‘g‘ri javob"
        SHORT_ANSWER = "short_answer", "Qisqa javob"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    question_type = models.CharField(max_length=20, choices=Type.choices)
    prompt = models.TextField()
    explanation = models.TextField(blank=True)
    points = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(
                fields=["quiz", "position"], name="unique_quiz_question_position"
            ),
            models.CheckConstraint(condition=Q(points__gt=0), name="quiz_question_points_positive"),
            models.CheckConstraint(
                condition=Q(position__gte=1), name="quiz_question_position_positive"
            ),
        )

    def __str__(self):
        return f"{self.quiz}: question {self.position}"


class Choice(TimeStampedModel):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(max_length=1000)
    is_correct = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(
                fields=["question", "position"], name="unique_question_choice_position"
            ),
            models.CheckConstraint(
                condition=Q(position__gte=1), name="quiz_choice_position_positive"
            ),
        )

    def __str__(self):
        return f"{self.question} — choice {self.position}"


class VersionQuestion(TimeStampedModel):
    version = models.ForeignKey(QuizVersion, on_delete=models.PROTECT, related_name="questions")
    question_type = models.CharField(max_length=20, choices=Question.Type.choices)
    prompt = models.TextField()
    explanation = models.TextField(blank=True)
    points = models.DecimalField(max_digits=8, decimal_places=2)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(
                fields=["version", "position"], name="unique_version_question_position"
            ),
            models.CheckConstraint(
                condition=Q(points__gt=0), name="version_question_points_positive"
            ),
        )

    def __str__(self):
        return f"{self.version}: question {self.position}"

    def save(self, *args, **kwargs):
        if self.pk and VersionQuestion.objects.filter(pk=self.pk).exists():
            raise ValidationError("Published quiz questions are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Published quiz questions cannot be deleted.")


class VersionChoice(TimeStampedModel):
    question = models.ForeignKey(VersionQuestion, on_delete=models.PROTECT, related_name="choices")
    text = models.CharField(max_length=1000)
    is_correct = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ("position",)
        constraints = (
            models.UniqueConstraint(
                fields=["question", "position"], name="unique_version_choice_position"
            ),
        )

    def __str__(self):
        return f"{self.question}: choice {self.position}"

    def save(self, *args, **kwargs):
        if self.pk and VersionChoice.objects.filter(pk=self.pk).exists():
            raise ValidationError("Published quiz choices are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Published quiz choices cannot be deleted.")


class QuizAttempt(TimeStampedModel):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "Davom etmoqda"
        SUBMITTED = "submitted", "Yuborilgan"
        EXPIRED = "expired", "Muddat tugagan"

    version = models.ForeignKey(QuizVersion, on_delete=models.PROTECT, related_name="attempts")
    student = models.ForeignKey(
        "students.StudentProfile", on_delete=models.PROTECT, related_name="quiz_attempts"
    )
    competition_registration = models.ForeignKey(
        "competitions.CompetitionRegistration",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attempts",
    )
    started_at = models.DateTimeField()
    deadline_at = models.DateTimeField(db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.IN_PROGRESS, db_index=True
    )
    score = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_score = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    needs_review = models.BooleanField(default=False)

    class Meta:
        ordering = ("-started_at",)
        indexes = (models.Index(fields=["student", "status"]),)
        constraints = (
            models.CheckConstraint(
                condition=Q(deadline_at__gt=models.F("started_at")),
                name="quiz_attempt_deadline_after_start",
            ),
            models.CheckConstraint(
                condition=Q(score__gte=0) & Q(max_score__gte=0),
                name="quiz_attempt_scores_non_negative",
            ),
        )

    def __str__(self):
        return f"{self.student} — {self.version}"


class Answer(TimeStampedModel):
    attempt = models.ForeignKey(QuizAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(VersionQuestion, on_delete=models.PROTECT, related_name="answers")
    selected_choices = models.ManyToManyField(VersionChoice, blank=True, related_name="answers")
    response_text = models.TextField(blank=True)
    is_correct = models.BooleanField(null=True, blank=True)
    points_awarded = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    answered_at = models.DateTimeField()
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_quiz_answers",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=1000, blank=True)

    class Meta:
        ordering = ("question__position",)
        constraints = (
            models.UniqueConstraint(fields=["attempt", "question"], name="unique_attempt_answer"),
            models.CheckConstraint(
                condition=Q(points_awarded__gte=0), name="quiz_answer_points_non_negative"
            ),
        )

    def __str__(self):
        return f"{self.attempt}: answer {self.question.position}"

    def clean(self):
        super().clean()
        if self.question_id and self.points_awarded > self.question.points:
            raise ValidationError(
                {"points_awarded": "Awarded points cannot exceed question points."}
            )


class QuizImport(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        PROCESSING = "processing", "Qayta ishlanmoqda"
        NEEDS_REVIEW = "needs_review", "Ko‘rib chiqish kerak"
        FAILED = "failed", "Xato"

    quiz = models.ForeignKey(Quiz, on_delete=models.PROTECT, related_name="imports")
    source_file = models.FileField(
        upload_to=quiz_import_upload_to,
        validators=[validate_quiz_import_file],
    )
    original_filename = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    error_message = models.TextField(blank=True)
    parsed_question_count = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_quiz_imports",
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.original_filename} — {self.get_status_display()}"

    def clean(self):
        super().clean()
        if self.quiz_id and self.quiz.status != Quiz.Status.DRAFT:
            raise ValidationError({"quiz": "Imports can only be added to draft quizzes."})

    def save(self, *args, **kwargs):
        if self.source_file and not self.original_filename:
            name = self.source_file.name.replace("\\", "/").rsplit("/", 1)[-1]
            self.original_filename = name[:255]
        super().save(*args, **kwargs)
