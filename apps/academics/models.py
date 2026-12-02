from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.accounts.models import User
from apps.common.models import TimeStampedModel


class ActiveModel(TimeStampedModel):
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        abstract = True


class CourseCategory(ActiveModel):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "course categories"

    def __str__(self):
        return self.name


class Course(ActiveModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Qoralama"
        PUBLISHED = "published", "Nashr etilgan"
        ARCHIVED = "archived", "Arxivlangan"

    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    description = models.TextField(blank=True)
    duration_weeks = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    price = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(0)])
    category = models.ForeignKey(CourseCategory, on_delete=models.PROTECT, related_name="courses")
    image = models.ImageField(upload_to="courses/%Y/%m/", blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_courses",
    )

    class Meta:
        ordering = ("name",)
        indexes = (models.Index(fields=["status", "is_active"]),)
        constraints = (
            models.CheckConstraint(condition=Q(price__gte=0), name="course_price_non_negative"),
            models.CheckConstraint(
                condition=Q(duration_weeks__gte=1), name="course_duration_positive"
            ),
        )

    def __str__(self):
        return self.name


class TeacherProfile(ActiveModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="teacher_profile",
    )
    specialization = models.CharField(max_length=180)
    experience_years = models.PositiveSmallIntegerField(default=0)
    biography = models.TextField(blank=True)
    certificates = models.JSONField(default=list, blank=True)

    def __str__(self):
        return self.user.full_name or self.user.email

    def clean(self):
        super().clean()
        if self.user_id and self.user.role != User.Role.TEACHER:
            raise ValidationError({"user": "Teacher profile must belong to a teacher account."})


class StudyGroup(ActiveModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Rejalashtirilgan"
        ACTIVE = "active", "Faol"
        COMPLETED = "completed", "Yakunlangan"
        CANCELLED = "cancelled", "Bekor qilingan"

    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="groups")
    teacher = models.ForeignKey(TeacherProfile, on_delete=models.PROTECT, related_name="groups")
    name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    capacity = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PLANNED, db_index=True
    )

    class Meta:
        ordering = ("start_date", "name")
        indexes = (
            models.Index(fields=["course", "status"]),
            models.Index(fields=["teacher", "status"]),
        )
        constraints = (
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")), name="group_end_after_start"
            ),
            models.CheckConstraint(condition=Q(capacity__gte=1), name="group_capacity_positive"),
        )

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "End date cannot be before start date."})
        if self.course_id and not self.course.is_active:
            raise ValidationError({"course": "Inactive courses cannot have active groups."})
        if self.teacher_id and not self.teacher.is_active:
            raise ValidationError({"teacher": "Inactive teachers cannot lead groups."})


class Enrollment(ActiveModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Kutilmoqda"
        ACTIVE = "active", "Faol"
        COMPLETED = "completed", "Yakunlangan"
        WITHDRAWN = "withdrawn", "Chiqib ketgan"

    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "To‘lanmagan"
        PARTIAL = "partial", "Qisman to‘langan"
        PAID = "paid", "To‘langan"

    student = models.ForeignKey(
        "students.StudentProfile", on_delete=models.PROTECT, related_name="enrollments"
    )
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="enrollments")
    group = models.ForeignKey(StudyGroup, on_delete=models.PROTECT, related_name="enrollments")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    payment_status = models.CharField(
        max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.UNPAID
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-enrolled_at",)
        constraints = (
            models.UniqueConstraint(
                fields=["student", "group"], name="unique_student_group_enrollment"
            ),
        )
        indexes = (
            models.Index(fields=["student", "status"]),
            models.Index(fields=["group", "status"]),
        )

    def __str__(self):
        return f"{self.student} — {self.group}"

    def clean(self):
        super().clean()
        if self.group_id and self.course_id and self.group.course_id != self.course_id:
            raise ValidationError({"course": "Enrollment course must match the group's course."})


class Lesson(ActiveModel):
    group = models.ForeignKey(StudyGroup, on_delete=models.PROTECT, related_name="lessons")
    teacher = models.ForeignKey(TeacherProfile, on_delete=models.PROTECT, related_name="lessons")
    starts_at = models.DateTimeField(db_index=True)
    ends_at = models.DateTimeField()
    topic = models.CharField(max_length=240)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("starts_at",)
        indexes = (
            models.Index(fields=["group", "starts_at"]),
            models.Index(fields=["teacher", "starts_at"]),
        )
        constraints = (
            models.CheckConstraint(
                condition=Q(ends_at__gt=models.F("starts_at")), name="lesson_end_after_start"
            ),
        )

    def __str__(self):
        return f"{self.group}: {self.topic}"

    def clean(self):
        super().clean()
        if self.group_id and self.teacher_id and self.group.teacher_id != self.teacher_id:
            raise ValidationError({"teacher": "Lesson teacher must be assigned to this group."})
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError({"ends_at": "Lesson end must be after its start."})


class Attendance(ActiveModel):
    class Status(models.TextChoices):
        PRESENT = "present", "Keldi"
        ABSENT = "absent", "Kelmagan"
        LATE = "late", "Kechikkan"
        EXCUSED = "excused", "Uzrli"

    lesson = models.ForeignKey(Lesson, on_delete=models.PROTECT, related_name="attendance_records")
    student = models.ForeignKey(
        "students.StudentProfile", on_delete=models.PROTECT, related_name="attendance_records"
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    note = models.CharField(max_length=240, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="marked_attendance",
    )

    class Meta:
        ordering = ("student__user__full_name",)
        constraints = (
            models.UniqueConstraint(
                fields=["lesson", "student"], name="unique_lesson_student_attendance"
            ),
        )
        indexes = (models.Index(fields=["student", "status"]),)

    def __str__(self):
        return f"{self.student}: {self.get_status_display()}"

    def clean(self):
        super().clean()
        if self.lesson_id and self.student_id:
            is_enrolled = Enrollment.objects.filter(
                group_id=self.lesson.group_id,
                student_id=self.student_id,
                status__in=(Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED),
            ).exists()
            if not is_enrolled:
                raise ValidationError(
                    {"student": "Student is not enrolled in this lesson's group."}
                )
