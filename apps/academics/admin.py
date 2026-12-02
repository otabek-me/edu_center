from django import forms
from django.contrib import admin

from apps.academics.models import (
    Attendance,
    Course,
    CourseCategory,
    Enrollment,
    Lesson,
    StudyGroup,
    TeacherProfile,
)
from apps.academics.services import enroll_student, record_attendance
from apps.accounts.models import User
from apps.students.models import StudentProfile


class RoleScopedAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
            User.Role.TEACHER,
        }

    def has_view_permission(self, request, obj=None):
        if not self.has_module_permission(request):
            return False
        if obj is None or getattr(request.user, "role", None) != User.Role.TEACHER:
            return True
        return self.get_queryset(request).filter(pk=obj.pk).exists()

    def has_add_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
        }

    def has_change_permission(self, request, obj=None):
        return self.has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_add_permission(request)

    def get_readonly_fields(self, request, obj=None):
        if (
            getattr(request.user, "role", None) == User.Role.TEACHER
            and not request.user.is_superuser
        ):
            return tuple(field.name for field in self.model._meta.fields)
        return super().get_readonly_fields(request, obj)


class EnrollmentAdminForm(forms.ModelForm):
    class Meta:
        model = Enrollment
        fields = ("student", "group", "payment_status")


class AttendanceAdminForm(forms.ModelForm):
    class Meta:
        model = Attendance
        fields = ("lesson", "student", "status", "note")


@admin.register(CourseCategory)
class CourseCategoryAdmin(RoleScopedAdmin):
    list_display = ("name", "slug", "is_active")
    search_fields = ("name",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Course)
class CourseAdmin(RoleScopedAdmin):
    list_display = ("name", "category", "status", "duration_weeks", "price", "is_active")
    list_filter = ("status", "category", "is_active")
    search_fields = ("name", "description")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(groups__teacher__user=request.user).distinct()
        return queryset

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(TeacherProfile)
class TeacherProfileAdmin(RoleScopedAdmin):
    list_display = ("teacher_name", "specialization", "experience_years", "is_active")
    list_filter = ("is_active",)
    search_fields = ("user__full_name", "user__email", "specialization")
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description="Teacher")
    def teacher_name(self, obj):
        return obj.user.full_name or obj.user.email

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = User.objects.filter(role=User.Role.TEACHER)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(user=request.user)
        return queryset


@admin.register(StudyGroup)
class StudyGroupAdmin(RoleScopedAdmin):
    list_display = ("name", "course", "teacher", "start_date", "end_date", "capacity", "status")
    list_filter = ("status", "course", "teacher")
    search_fields = ("name", "course__name", "teacher__user__full_name")
    autocomplete_fields = ("course", "teacher")
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(teacher__user=request.user)
        return queryset


@admin.register(Enrollment)
class EnrollmentAdmin(RoleScopedAdmin):
    form = EnrollmentAdminForm
    list_display = ("student", "course", "group", "status", "payment_status", "enrolled_at")
    list_filter = ("status", "payment_status", "course")
    search_fields = ("student__user__full_name", "student__student_code", "group__name")
    autocomplete_fields = ("student", "group")
    readonly_fields = ("enrolled_at", "created_at", "updated_at")
    fields = ("student", "group", "payment_status", "course", "status", "enrolled_at")

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return (
                "student",
                "course",
                "group",
                "status",
                "enrolled_at",
                "created_at",
                "updated_at",
            )
        return ("course", "status", "enrolled_at", "created_at", "updated_at")

    def save_model(self, request, obj, form, change):
        if change:
            super().save_model(request, obj, form, change)
            return
        enrollment = enroll_student(
            form.cleaned_data["student"].pk,
            form.cleaned_data["group"].pk,
            request.user,
        )
        enrollment.payment_status = form.cleaned_data["payment_status"]
        enrollment.save(update_fields=["payment_status", "updated_at"])
        obj.pk = enrollment.pk
        obj._state.adding = False
        obj.refresh_from_db()

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(group__teacher__user=request.user)
        return queryset


@admin.register(Lesson)
class LessonAdmin(RoleScopedAdmin):
    list_display = ("topic", "group", "teacher", "starts_at", "ends_at", "is_active")
    list_filter = ("is_active", "teacher")
    search_fields = ("topic", "group__name", "teacher__user__full_name")
    autocomplete_fields = ("group", "teacher")
    readonly_fields = ("created_at", "updated_at")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(teacher__user=request.user)
        return queryset


@admin.register(Attendance)
class AttendanceAdmin(RoleScopedAdmin):
    form = AttendanceAdminForm
    list_display = ("lesson", "student", "status", "marked_by", "created_at")
    list_filter = ("status", "lesson__group", "created_at")
    search_fields = ("student__user__full_name", "student__student_code", "lesson__topic")
    autocomplete_fields = ("lesson", "student")
    readonly_fields = ("marked_by", "created_at", "updated_at")
    fields = ("lesson", "student", "status", "note", "marked_by", "created_at", "updated_at")

    def has_add_permission(self, request):
        return request.user.is_superuser or getattr(request.user, "role", None) in {
            User.Role.ADMIN,
            User.Role.SUPERADMIN,
            User.Role.TEACHER,
        }

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return ("marked_by", "created_at", "updated_at")

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            if db_field.name == "lesson":
                kwargs["queryset"] = Lesson.objects.filter(teacher__user=request.user)
            elif db_field.name == "student":
                from apps.academics.models import Enrollment

                kwargs["queryset"] = StudentProfile.objects.filter(
                    enrollments__group__teacher__user=request.user,
                    enrollments__status=Enrollment.Status.ACTIVE,
                ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, "role", None) == User.Role.TEACHER:
            return queryset.filter(lesson__teacher__user=request.user)
        return queryset

    def save_model(self, request, obj, form, change):
        if change:
            raise PermissionError("Attendance records cannot be edited.")
        attendance = record_attendance(
            form.cleaned_data["lesson"].pk,
            form.cleaned_data["student"].pk,
            form.cleaned_data["status"],
            request.user,
            form.cleaned_data["note"],
        )
        obj.pk = attendance.pk
        obj._state.adding = False
        obj.refresh_from_db()
