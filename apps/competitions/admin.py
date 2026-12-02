from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q

from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.competitions.services import CompetitionServiceError, publish_competition_results
from apps.quizzes.admin import QuizStaffAdmin


@admin.register(Competition)
class CompetitionAdmin(QuizStaffAdmin):
    list_display = (
        "title",
        "quiz_version",
        "status",
        "entry_fee",
        "starts_at",
        "ends_at",
        "registered_count",
        "results_published_at",
    )
    list_filter = ("status", "leaderboard_enabled", "certificates_enabled", "starts_at")
    search_fields = ("title", "slug", "quiz_version__quiz__title")
    readonly_fields = ("results_published_at", "created_by", "created_at", "updated_at")
    actions = ("publish_selected_results",)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .annotate(
                _registered_count=Count(
                    "registrations",
                    filter=Q(registrations__status=CompetitionRegistration.Status.REGISTERED),
                )
            )
        )

    @admin.display(description="Participants", ordering="_registered_count")
    def registered_count(self, obj):
        return obj._registered_count

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Publish selected competition results")
    def publish_selected_results(self, request, queryset):
        for competition in queryset:
            try:
                results = publish_competition_results(competition.pk, request.user)
            except (CompetitionServiceError, PermissionDenied) as error:
                self.message_user(request, f"{competition}: {error}", level=messages.ERROR)
            else:
                self.message_user(
                    request,
                    f"{competition}: published {len(results)} result(s).",
                    level=messages.SUCCESS,
                )


@admin.register(CompetitionRegistration)
class CompetitionRegistrationAdmin(QuizStaffAdmin):
    list_display = ("competition", "student", "status", "registered_at")
    list_filter = ("status", "competition")
    search_fields = ("competition__title", "student__student_code", "student__user__email")
    readonly_fields = tuple(field.name for field in CompetitionRegistration._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CompetitionResult)
class CompetitionResultAdmin(QuizStaffAdmin):
    list_display = (
        "registration",
        "rank",
        "score",
        "max_score",
        "elapsed_seconds",
        "passed",
    )
    list_filter = ("passed", "registration__competition")
    search_fields = ("registration__competition__title", "registration__student__student_code")
    readonly_fields = tuple(field.name for field in CompetitionResult._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
