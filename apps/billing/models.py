import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class Invoice(TimeStampedModel):
    class Status(models.TextChoices):
        OPEN = "open", "Ochilgan"
        PARTIALLY_PAID = "partially_paid", "Qisman to‘langan"
        PAID = "paid", "To‘langan"
        CANCELLED = "cancelled", "Bekor qilingan"

    enrollment = models.OneToOneField(
        "academics.Enrollment",
        on_delete=models.PROTECT,
        related_name="invoice",
        null=True,
        blank=True,
    )
    competition_registration = models.OneToOneField(
        "competitions.CompetitionRegistration",
        on_delete=models.PROTECT,
        related_name="invoice",
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    currency = models.CharField(max_length=3, default="UZS")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=(
                    Q(enrollment__isnull=False, competition_registration__isnull=True)
                    | Q(enrollment__isnull=True, competition_registration__isnull=False)
                ),
                name="invoice_exactly_one_billable",
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="invoice_amount_positive"),
            models.CheckConstraint(condition=Q(currency="UZS"), name="invoice_currency_uzs"),
        )

    def __str__(self):
        return f"Invoice #{self.pk} — {self.amount} {self.currency}"


class PaymentTransaction(TimeStampedModel):
    class Provider(models.TextChoices):
        PAYME = "payme", "Payme"
        CLICK = "click", "Click"
        MANUAL = "manual", "Qo‘lbola/offlayn"

    class Status(models.TextChoices):
        INITIATED = "initiated", "Boshlangan"
        PROCESSING = "processing", "Qayta ishlanmoqda"
        SUCCEEDED = "succeeded", "Muvaffaqiyatli"
        FAILED = "failed", "Xato"
        CANCELLED = "cancelled", "Bekor qilingan"
        REFUNDED = "refunded", "Qaytarilgan"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    provider = models.CharField(max_length=12, choices=Provider.choices, db_index=True)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    currency = models.CharField(max_length=3, default="UZS")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.INITIATED,
        db_index=True,
    )
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    provider_transaction_id = models.CharField(max_length=128, blank=True)
    provider_created_at = models.BigIntegerField(null=True, blank=True)
    provider_performed_at = models.BigIntegerField(null=True, blank=True)
    provider_cancelled_at = models.BigIntegerField(null=True, blank=True)
    provider_cancel_reason = models.IntegerField(null=True, blank=True)
    manual_reference = models.CharField(max_length=160, blank=True)
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payment_transactions",
    )
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_positive"),
            models.CheckConstraint(condition=Q(currency="UZS"), name="payment_currency_uzs"),
            models.UniqueConstraint(
                fields=("provider", "provider_transaction_id"),
                condition=~Q(provider_transaction_id=""),
                name="unique_provider_transaction_id",
            ),
            models.UniqueConstraint(
                fields=("provider", "manual_reference"),
                condition=Q(provider="manual") & ~Q(manual_reference=""),
                name="unique_manual_payment_reference",
            ),
        )

    def __str__(self):
        return f"{self.provider}: {self.amount} {self.currency} ({self.status})"
