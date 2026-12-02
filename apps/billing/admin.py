from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.billing.models import Invoice, PaymentTransaction
from apps.billing.services import BillingError, record_manual_payment


class BillingAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
        }

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request) and obj is None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(BillingAdmin):
    list_display = (
        "id",
        "billable_item",
        "amount",
        "currency",
        "status",
        "created_at",
    )
    list_filter = ("status", "currency")
    search_fields = (
        "enrollment__student__student_code",
        "enrollment__student__user__email",
        "competition_registration__student__student_code",
        "competition_registration__competition__title",
    )
    readonly_fields = tuple(field.name for field in Invoice._meta.fields)

    @admin.display(description="Billable item")
    def billable_item(self, obj):
        if obj.enrollment_id:
            return f"Course enrollment #{obj.enrollment_id}"
        return f"Competition registration #{obj.competition_registration_id}"

    def has_add_permission(self, request):
        return False


class ManualPaymentForm(forms.ModelForm):
    class Meta:
        model = PaymentTransaction
        fields = ("invoice", "amount", "manual_reference", "note")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["manual_reference"].required = True
        self.fields["invoice"].queryset = Invoice.objects.filter(
            status__in=(Invoice.Status.OPEN, Invoice.Status.PARTIALLY_PAID)
        )


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(BillingAdmin):
    form = ManualPaymentForm
    list_display = (
        "id",
        "invoice",
        "provider",
        "amount",
        "currency",
        "status",
        "manual_reference",
        "created_at",
    )
    list_filter = ("provider", "status", "currency")
    search_fields = ("provider_transaction_id", "manual_reference", "invoice__id")
    readonly_fields = tuple(field.name for field in PaymentTransaction._meta.fields)

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields
        return ()

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request) and obj is None

    def save_model(self, request, obj, form, change):
        if change:
            raise PermissionDenied("Payment transactions cannot be edited.")
        if (
            getattr(request.user, "role", None) not in {User.Role.ADMIN, User.Role.SUPERADMIN}
            and not request.user.is_superuser
        ):
            raise PermissionDenied("Only center administrators may record payments.")
        try:
            payment = record_manual_payment(
                invoice_id=form.cleaned_data["invoice"].pk,
                amount=form.cleaned_data["amount"],
                reference=form.cleaned_data["manual_reference"],
                note=form.cleaned_data["note"],
                actor=request.user,
            )
        except BillingError as error:
            raise ValidationError(str(error)) from error
        obj.pk = payment.pk
        obj._state.adding = False

    def response_add(self, request, obj, post_url_continue=None):
        self.message_user(request, "Manual payment recorded and verified.", messages.SUCCESS)
        return super().response_add(request, obj, post_url_continue)
