from django.contrib import admin, messages

from apps.academics.models import Enrollment
from apps.accounts.models import User
from apps.students.models import StudentProfile
from apps.students.services import StudentApplicationError, review_application


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "student_code",
        "student_name",
        "application_status",
        "user_email",
        "created_at",
    )
    list_filter = ("application_status", "created_at")
    search_fields = ("student_code", "user__full_name", "user__email", "user__phone_number")
    readonly_fields = (
        "user",
        "student_code",
        "application_status",
        "reviewed_by",
        "reviewed_at",
        "created_at",
        "updated_at",
    )
    actions = ("approve_applications", "reject_applications")

    @admin.display(description="Student")
    def student_name(self, obj):
        return obj.user.full_name or obj.user.email

    @admin.display(description="Email")
    def user_email(self, obj):
        return obj.user.email

    def get_queryset(self, request):
        queryset = super().get_queryset(request).select_related("user", "reviewed_by")
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            queryset = queryset.filter(
                pk__in=Enrollment.objects.filter(group__teacher__user=request.user).values(
                    "student_id"
                )
            )
        return queryset

    def has_module_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
            User.Role.TEACHER,
        }

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
        }

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    def get_actions(self, request):
        actions = super().get_actions(request)
        if (
            getattr(request.user, "role", None) == User.Role.TEACHER
            and not request.user.is_superuser
        ):
            actions.clear()
        return actions

    @admin.action(description="Approve selected applications")
    def approve_applications(self, request, queryset):
        self._review_selected(request, queryset, approved=True)

    @admin.action(description="Reject selected applications")
    def reject_applications(self, request, queryset):
        self._review_selected(request, queryset, approved=False)

    def _review_selected(self, request, queryset, approved):
        reviewed = 0
        for profile in queryset.select_related("user"):
            try:
                review_application(profile.pk, request.user, approved)
                reviewed += 1
            except StudentApplicationError as error:
                self.message_user(request, str(error), level=messages.ERROR)
        if reviewed:
            self.message_user(request, f"{reviewed} application(s) reviewed.")
