from django.contrib import admin
from django.core.exceptions import ValidationError

from apps.accounts.models import User
from apps.notifications.services import notify_badge_awarded
from apps.rankings.models import Badge, Certificate, PointTransaction, StudentBadge


class RankingStaffAdmin(admin.ModelAdmin):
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
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PointTransaction)
class PointTransactionAdmin(RankingStaffAdmin):
    list_display = ("student", "source_type", "points", "created_at", "created_by")
    list_filter = ("source_type", "created_at")
    search_fields = ("student__student_code", "student__user__email", "note")
    readonly_fields = tuple(field.name for field in PointTransaction._meta.fields)

    def has_add_permission(self, request):
        return False


@admin.register(Badge)
class BadgeAdmin(RankingStaffAdmin):
    list_display = ("name", "slug", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "slug", "description")
    readonly_fields = ("created_at", "updated_at")


@admin.register(StudentBadge)
class StudentBadgeAdmin(RankingStaffAdmin):
    list_display = ("student", "badge", "awarded_at", "awarded_by")
    list_filter = ("badge", "awarded_at")
    search_fields = ("student__student_code", "student__user__email", "badge__name")
    readonly_fields = ("awarded_at", "awarded_by", "created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        if change:
            raise ValidationError("Badge awards cannot be edited.")
        obj.awarded_by = request.user
        super().save_model(request, obj, form, change)
        notify_badge_awarded(obj)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request) and obj is None


@admin.register(Certificate)
class CertificateAdmin(RankingStaffAdmin):
    list_display = ("competition_result", "issued_at", "verification_code")
    search_fields = (
        "competition_result__registration__student__student_code",
        "competition_result__registration__competition__title",
    )
    readonly_fields = tuple(field.name for field in Certificate._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)
