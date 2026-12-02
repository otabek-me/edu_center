from django.contrib import admin

from apps.audit.models import AuditEvent


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("event_type", "email", "target_type", "target_id", "remote_ip", "created_at")
    list_filter = ("event_type", "created_at")
    search_fields = ("email", "remote_ip")
    readonly_fields = (
        "event_type",
        "actor",
        "email",
        "remote_ip",
        "user_agent",
        "created_at",
    )
    ordering = ("-created_at",)

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
