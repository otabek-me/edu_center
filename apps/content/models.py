from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.common.models import TimeStampedModel


class PostCategory(TimeStampedModel):
    name = models.CharField(max_length=120, unique=True)
    slug = models.SlugField(max_length=140, unique=True)
    description = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ("name",)
        verbose_name_plural = "post categories"

    def __str__(self):
        return self.name


class Tag(TimeStampedModel):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Post(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Qoralama"
        PUBLISHED = "published", "Nashr etilgan"
        ARCHIVED = "archived", "Arxivlangan"

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    summary = models.CharField(max_length=280)
    content = models.TextField()
    cover_image = models.ImageField(upload_to="news/%Y/%m/", blank=True)
    category = models.ForeignKey(PostCategory, on_delete=models.PROTECT, related_name="posts")
    tags = models.ManyToManyField(Tag, blank=True, related_name="posts")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="posts",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    meta_title = models.CharField(max_length=200, blank=True)
    meta_description = models.CharField(max_length=300, blank=True)
    og_image = models.ImageField(upload_to="news/og/%Y/%m/", blank=True)
    view_count = models.PositiveBigIntegerField(default=0)

    class Meta:
        ordering = ("-published_at", "-created_at")
        indexes = (models.Index(fields=["status", "published_at"]),)
        constraints = (
            models.CheckConstraint(
                condition=(~Q(status="published") | Q(published_at__isnull=False)),
                name="published_post_requires_date",
            ),
        )

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()

    @property
    def seo_title(self):
        return self.meta_title or self.title

    @property
    def seo_description(self):
        return self.meta_description or self.summary


class ConsultationRequest(TimeStampedModel):
    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        CONTACTED = "contacted", "Bog‘lanilgan"
        CLOSED = "closed", "Yopilgan"

    full_name = models.CharField(max_length=140)
    email = models.EmailField(blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    message = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW, db_index=True
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=~Q(email="") | ~Q(phone_number=""),
                name="consultation_requires_contact",
            ),
        )

    def __str__(self):
        return f"{self.full_name} ({self.created_at:%Y-%m-%d})"

    def clean(self):
        super().clean()
        if not self.email and not self.phone_number:
            raise ValidationError("Provide either an email address or a phone number.")
