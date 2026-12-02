from typing import ClassVar

from django import forms
from django.contrib import admin, messages
from django.db import transaction

from apps.accounts.models import User
from apps.quizzes.models import (
    Answer,
    Choice,
    Question,
    Quiz,
    QuizAttempt,
    QuizImport,
    QuizVersion,
    VersionChoice,
    VersionQuestion,
)
from apps.quizzes.services import QuizServiceError, publish_quiz, review_answer
from apps.quizzes.tasks import process_quiz_import_task


class QuizStaffAdmin(admin.ModelAdmin):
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
        return self.has_module_permission(request)


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0
    show_change_link = True


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 2


class QuizImportAdminForm(forms.ModelForm):
    class Meta:
        model = QuizImport
        fields = ("quiz", "source_file")

    def clean_quiz(self):
        quiz = self.cleaned_data["quiz"]
        if quiz.status != Quiz.Status.DRAFT:
            raise forms.ValidationError("Imports can only be added to draft quizzes.")
        return quiz


@admin.register(Quiz)
class QuizAdmin(QuizStaffAdmin):
    list_display = ("title", "course", "status", "is_active", "duration_seconds", "attempt_limit")
    list_filter = ("status", "is_active", "course")
    search_fields = ("title", "slug", "course__name")
    prepopulated_fields: ClassVar = {"slug": ("title",)}
    autocomplete_fields = ("course",)
    inlines = (QuestionInline,)
    readonly_fields = ("created_by", "created_at", "updated_at")
    actions = ("publish_selected_quizzes",)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    @admin.action(description="Publish selected quizzes as new versions")
    def publish_selected_quizzes(self, request, queryset):
        for quiz in queryset:
            try:
                version = publish_quiz(quiz.pk, request.user)
            except QuizServiceError as error:
                self.message_user(
                    request,
                    f"{quiz}: {error}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"{quiz}: published version {version.version_number}.",
                    level=messages.SUCCESS,
                )


@admin.register(Question)
class QuestionAdmin(QuizStaffAdmin):
    list_display = ("quiz", "position", "question_type", "points")
    list_filter = ("question_type", "quiz")
    search_fields = ("prompt", "quiz__title")
    autocomplete_fields = ("quiz",)
    inlines = (ChoiceInline,)


@admin.register(QuizVersion)
class QuizVersionAdmin(QuizStaffAdmin):
    list_display = ("quiz", "version_number", "published_at")
    readonly_fields = tuple(field.name for field in QuizVersion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(QuizImport)
class QuizImportAdmin(QuizStaffAdmin):
    form = QuizImportAdminForm
    actions = ("retry_failed_imports",)
    list_display = (
        "original_filename",
        "quiz",
        "status",
        "parsed_question_count",
        "created_by",
        "created_at",
    )
    list_filter = ("status", "created_at")
    search_fields = ("original_filename", "quiz__title", "created_by__email")
    autocomplete_fields = ("quiz",)
    readonly_fields = (
        "original_filename",
        "status",
        "error_message",
        "parsed_question_count",
        "created_by",
        "started_at",
        "finished_at",
        "created_at",
        "updated_at",
    )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return tuple(field.name for field in self.model._meta.fields)
        return super().get_readonly_fields(request, obj)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and obj is None

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Retry selected failed quiz imports")
    def retry_failed_imports(self, request, queryset):
        queued = 0
        for quiz_import in queryset.filter(status=QuizImport.Status.FAILED):
            quiz_import.status = QuizImport.Status.PENDING
            quiz_import.error_message = ""
            quiz_import.parsed_question_count = 0
            quiz_import.started_at = None
            quiz_import.finished_at = None
            quiz_import.save(
                update_fields=[
                    "status",
                    "error_message",
                    "parsed_question_count",
                    "started_at",
                    "finished_at",
                    "updated_at",
                ]
            )
            transaction.on_commit(
                lambda import_id=quiz_import.pk: process_quiz_import_task.delay(import_id)
            )
            queued += 1
        self.message_user(
            request,
            f"Queued {queued} failed quiz import(s) for retry.",
            level=messages.SUCCESS if queued else messages.WARNING,
        )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.original_filename = (
                form.cleaned_data["source_file"].name.replace("\\", "/").rsplit("/", 1)[-1][:255]
            )
            obj.created_by = request.user
            obj.status = QuizImport.Status.PENDING
        super().save_model(request, obj, form, change)
        if not change:
            transaction.on_commit(lambda: process_quiz_import_task.delay(obj.pk))


@admin.register(QuizAttempt)
class QuizAttemptAdmin(QuizStaffAdmin):
    list_display = (
        "student",
        "version",
        "status",
        "score",
        "max_score",
        "needs_review",
        "started_at",
    )
    list_filter = (
        "status",
        "needs_review",
        "version__quiz",
        "competition_registration__competition",
    )
    search_fields = (
        "student__user__email",
        "student__student_code",
        "version__quiz__title",
        "competition_registration__competition__title",
    )
    readonly_fields = tuple(field.name for field in QuizAttempt._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Answer)
class AnswerAdmin(QuizStaffAdmin):
    fields = (
        "attempt",
        "question",
        "selected_choices",
        "response_text",
        "is_correct",
        "points_awarded",
        "reviewed_by",
        "reviewed_at",
        "review_note",
        "answered_at",
    )
    list_display = ("attempt", "question", "is_correct", "points_awarded", "answered_at")
    readonly_fields = (
        "attempt",
        "question",
        "selected_choices",
        "response_text",
        "is_correct",
        "reviewed_by",
        "reviewed_at",
        "answered_at",
    )

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None
            or (
                obj.question.question_type == Question.Type.SHORT_ANSWER
                and obj.attempt.status in {QuizAttempt.Status.SUBMITTED, QuizAttempt.Status.EXPIRED}
            )
        )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        answer = review_answer(
            obj.pk,
            form.cleaned_data["points_awarded"],
            request.user,
            form.cleaned_data["review_note"],
        )
        obj.pk = answer.pk
        obj._state.adding = False
        obj.refresh_from_db()


@admin.register(VersionQuestion)
class VersionQuestionAdmin(QuizStaffAdmin):
    list_display = ("version", "position", "question_type", "points")
    readonly_fields = tuple(field.name for field in VersionQuestion._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(VersionChoice)
class VersionChoiceAdmin(QuizStaffAdmin):
    list_display = ("question", "position", "text", "is_correct")
    readonly_fields = tuple(field.name for field in VersionChoice._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
