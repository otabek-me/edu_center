from django.contrib import admin
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib import messages
from django import forms
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from django.views.generic.edit import FormView

from apps.academics.models import (
    Course,
    CourseCategory,
    Enrollment,
    Lesson,
    StudyGroup,
    TeacherProfile,
)
from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.students.models import StudentProfile
from apps.billing.models import Invoice
from apps.competitions.models import Competition
from apps.content.models import ConsultationRequest
from apps.academics.services import enroll_student
from apps.quizzes.models import QuizAttempt, QuizImport
from apps.students.services import StudentApplicationError, review_application


def _admin_navigation(request):
    if not request.user.is_staff:
        return []
    return [
        {
            "name": app["name"],
            "models": [
                {"name": model["name"], "url": model["admin_url"]}
                for model in app["models"]
                if model.get("admin_url")
            ],
        }
        for app in admin.site.get_app_list(request)
    ]


def _admin_changelist_url(app_model, available_urls):
    url = reverse(f"admin:{app_model}_changelist")
    return url if url in available_urls else None


def _staff_dashboard(request):
    now = timezone.now()
    admin_navigation = _admin_navigation(request)
    available_urls = {
        model["url"] for app in admin_navigation for model in app["models"] if model["url"]
    }

    metrics = (
        (
            "Kutilayotgan arizalar",
            StudentProfile.objects.filter(
                application_status=StudentProfile.ApplicationStatus.PENDING
            ).count(),
            "students_studentprofile",
        ),
        (
            "Faol o‘quvchilar",
            StudentProfile.objects.filter(
                application_status=StudentProfile.ApplicationStatus.APPROVED,
                user__status=User.Status.ACTIVE,
                user__is_active=True,
            ).count(),
            "students_studentprofile",
        ),
        (
            "Ochiq kurslar",
            Course.objects.filter(status=Course.Status.PUBLISHED, is_active=True).count(),
            "academics_course",
        ),
        (
            "Faol guruhlar",
            StudyGroup.objects.filter(status=StudyGroup.Status.ACTIVE, is_active=True).count(),
            "academics_studygroup",
        ),
        (
            "Yaqinlashayotgan darslar",
            Lesson.objects.filter(is_active=True, starts_at__gte=now).count(),
            "academics_lesson",
        ),
        (
            "Tekshiruvdagi testlar",
            QuizAttempt.objects.filter(
                status=QuizAttempt.Status.SUBMITTED,
                needs_review=True,
            ).count(),
            "quizzes_quizattempt",
        ),
        (
            "Ko‘rib chiqiladigan importlar",
            QuizImport.objects.filter(status=QuizImport.Status.NEEDS_REVIEW).count(),
            "quizzes_quizimport",
        ),
        (
            "Ochiq hisob-fakturalar",
            Invoice.objects.filter(
                status__in=(Invoice.Status.OPEN, Invoice.Status.PARTIALLY_PAID)
            ).count(),
            "billing_invoice",
        ),
        (
            "Yangi murojaatlar",
            ConsultationRequest.objects.filter(status=ConsultationRequest.Status.NEW).count(),
            "content_consultationrequest",
        ),
    )
    metric_cards = [
        {
            "label": label,
            "value": value,
            "url": {
                "students_studentprofile": reverse("panel:students"),
                "academics_course": reverse("panel:courses"),
                "academics_studygroup": reverse("panel:groups"),
                "academics_lesson": reverse("panel:groups"),
                "quizzes_quizattempt": None,
                "quizzes_quizimport": None,
                "billing_invoice": None,
                "content_consultationrequest": None,
            }.get(model),
        }
        for label, value, model in metrics
    ]

    return render(
        request,
        "dashboard/staff.html",
        {
            "admin_navigation": admin_navigation,
            "metric_cards": metric_cards,
            "pending_applications": StudentProfile.objects.filter(
                application_status=StudentProfile.ApplicationStatus.PENDING
            )
            .select_related("user")
            .order_by("created_at")[:6],
            "review_imports": QuizImport.objects.filter(status=QuizImport.Status.NEEDS_REVIEW)
            .select_related("quiz")
            .order_by("-created_at")[:6],
            "upcoming_competitions": Competition.objects.filter(
                status=Competition.Status.PUBLISHED,
                starts_at__gte=now,
            ).order_by("starts_at")[:5],
            "recent_activity": AuditEvent.objects.select_related("actor").order_by("-created_at")[
                :8
            ],
        },
    )


def _teacher_dashboard(request):
    teacher_profile = TeacherProfile.objects.filter(user=request.user).first()
    groups = StudyGroup.objects.none()
    lessons = Lesson.objects.none()
    active_students = 0

    if teacher_profile:
        groups = (
            StudyGroup.objects.filter(
                teacher=teacher_profile,
                is_active=True,
                status__in=(StudyGroup.Status.PLANNED, StudyGroup.Status.ACTIVE),
            )
            .select_related("course")
            .annotate(
                active_student_count=Count(
                    "enrollments",
                    filter=Q(enrollments__status=Enrollment.Status.ACTIVE),
                )
            )
            .order_by("start_date", "name")
        )
        lessons = (
            Lesson.objects.filter(
                teacher=teacher_profile,
                is_active=True,
                starts_at__gte=timezone.now(),
            )
            .select_related("group", "group__course")
            .order_by("starts_at")[:8]
        )
        active_students = (
            Enrollment.objects.filter(
                group__teacher=teacher_profile,
                status=Enrollment.Status.ACTIVE,
            )
            .values("student_id")
            .distinct()
            .count()
        )

    return render(
        request,
        "dashboard/teacher.html",
        {
            "teacher_profile": teacher_profile,
            "groups": groups,
            "upcoming_lessons": lessons,
            "active_students": active_students,
            "admin_navigation": _admin_navigation(request),
        },
    )


@login_required
def dashboard_home(request):
    if request.user.role == User.Role.STUDENT:
        return redirect("students:dashboard")
    if request.user.role == User.Role.TEACHER:
        return _teacher_dashboard(request)
    if (
        request.user.role in {User.Role.ADMIN, User.Role.SUPERADMIN}
        or (
            request.user.is_superuser
            and request.user.role == User.Role.SUPERADMIN
        )
    ):
        return _staff_dashboard(request)
    raise PermissionDenied("This account cannot access a dashboard.")


class CenterAdminRequiredMixin(LoginRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        if request.user.role not in {User.Role.ADMIN, User.Role.SUPERADMIN} and not request.user.is_superuser:
            raise PermissionDenied("Bu bo‘lim markaz administratorlariga mo‘ljallangan.")
        return super().dispatch(request, *args, **kwargs)


class SearchFilterMixin:
    search_fields = ()
    filter_field = None

    def get_queryset(self):
        queryset = super().get_queryset()
        search = (self.request.GET.get("q") or "").strip()
        if search and self.search_fields:
            query = Q()
            for field in self.search_fields:
                query |= Q(**{f"{field}__icontains": search})
            queryset = queryset.filter(query)
        if self.filter_field:
            value = (self.request.GET.get("status") or "").strip()
            if value:
                queryset = queryset.filter(**{self.filter_field: value})
        return queryset


class CourseForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = (
            "name",
            "slug",
            "category",
            "description",
            "duration_weeks",
            "price",
            "image",
            "status",
            "is_active",
        )
        labels = {
            "name": "Kurs nomi",
            "slug": "URL manzili",
            "category": "Kategoriya",
            "description": "Tavsif",
            "duration_weeks": "Davomiylik (hafta)",
            "price": "Narxi (UZS)",
            "image": "Muqova rasmi",
            "status": "Nashr holati",
            "is_active": "Faol",
        }


class CourseCategoryForm(forms.ModelForm):
    class Meta:
        model = CourseCategory
        fields = ("name", "slug", "is_active")
        labels = {
            "name": "Kategoriya nomi",
            "slug": "URL manzili",
            "is_active": "Faol",
        }


class GroupForm(forms.ModelForm):
    class Meta:
        model = StudyGroup
        fields = ("course", "teacher", "name", "start_date", "end_date", "capacity", "status", "is_active")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "course": "Kurs",
            "teacher": "O‘qituvchi",
            "name": "Guruh nomi",
            "start_date": "Boshlanish sanasi",
            "end_date": "Yakunlanish sanasi",
            "capacity": "Sig‘imi",
            "status": "Holat",
            "is_active": "Faol",
        }


class CourseListView(CenterAdminRequiredMixin, SearchFilterMixin, ListView):
    model = Course
    template_name = "dashboard/modules/course_list.html"
    context_object_name = "objects"
    paginate_by = 20
    search_fields = ("name", "description", "slug")
    filter_field = "status"

    def get_queryset(self):
        return super().get_queryset().select_related("category").order_by("name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = CourseCategory.objects.filter(is_active=True).order_by("name")
        return context


class CourseDetailView(CenterAdminRequiredMixin, DetailView):
    model = Course
    template_name = "dashboard/modules/course_detail.html"
    context_object_name = "course"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["groups"] = self.object.groups.select_related("teacher__user").order_by("-start_date")[:20]
        return context


class CourseCreateView(CenterAdminRequiredMixin, CreateView):
    model = Course
    form_class = CourseForm
    template_name = "dashboard/modules/course_form.html"

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, "Kurs muvaffaqiyatli yaratildi.")
        return response

    def get_success_url(self):
        return reverse("dashboard:course-detail", args=[self.object.pk])


class CourseUpdateView(CenterAdminRequiredMixin, UpdateView):
    model = Course
    form_class = CourseForm
    template_name = "dashboard/modules/course_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Kurs ma’lumotlari saqlandi.")
        return response

    def get_success_url(self):
        return reverse("dashboard:course-detail", args=[self.object.pk])


class CourseCategoryCreateView(CenterAdminRequiredMixin, CreateView):
    model = CourseCategory
    form_class = CourseCategoryForm
    template_name = "dashboard/modules/category_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Kurs kategoriyasi yaratildi.")
        return response

    def get_success_url(self):
        return reverse("dashboard:courses")


class GroupListView(CenterAdminRequiredMixin, SearchFilterMixin, ListView):
    model = StudyGroup
    template_name = "dashboard/modules/group_list.html"
    context_object_name = "objects"
    paginate_by = 20
    search_fields = ("name", "course__name", "teacher__user__full_name")
    filter_field = "status"

    def get_queryset(self):
        return super().get_queryset().select_related("course", "teacher__user").order_by("-start_date")


class GroupDetailView(CenterAdminRequiredMixin, DetailView):
    model = StudyGroup
    template_name = "dashboard/modules/group_detail.html"
    context_object_name = "group"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["enrollments"] = (
            self.object.enrollments.select_related("student__user")
            .order_by("-enrolled_at")[:50]
        )
        return context


class GroupCreateView(CenterAdminRequiredMixin, CreateView):
    model = StudyGroup
    form_class = GroupForm
    template_name = "dashboard/modules/group_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Guruh yaratildi.")
        return response

    def get_success_url(self):
        return reverse("dashboard:group-detail", args=[self.object.pk])


class GroupUpdateView(CenterAdminRequiredMixin, UpdateView):
    model = StudyGroup
    form_class = GroupForm
    template_name = "dashboard/modules/group_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Guruh ma’lumotlari saqlandi.")
        return response

    def get_success_url(self):
        return reverse("dashboard:group-detail", args=[self.object.pk])


class StudentListView(CenterAdminRequiredMixin, SearchFilterMixin, ListView):
    model = StudentProfile
    template_name = "dashboard/modules/student_list.html"
    context_object_name = "objects"
    paginate_by = 20
    search_fields = ("user__full_name", "user__email", "user__phone_number", "student_code")
    filter_field = "application_status"

    def get_queryset(self):
        return super().get_queryset().select_related("user").order_by("-created_at")


class StudentCreateForm(forms.Form):
    email = forms.EmailField(label="Email manzili")
    full_name = forms.CharField(label="Ism va familiya", max_length=180)
    phone_number = forms.CharField(label="Telefon raqami", max_length=20)
    password = forms.CharField(label="Parol", widget=forms.PasswordInput)
    password_confirm = forms.CharField(label="Parolni tasdiqlang", widget=forms.PasswordInput)
    parent_name = forms.CharField(label="Ota-ona ismi", max_length=180, required=False)
    parent_phone = forms.CharField(label="Ota-ona telefoni", max_length=20, required=False)
    application_status = forms.ChoiceField(
        label="Ariza holati",
        choices=StudentProfile.ApplicationStatus.choices,
        initial=StudentProfile.ApplicationStatus.PENDING,
    )
    group = forms.ModelChoiceField(
        label="Guruh (ixtiyoriy)",
        queryset=StudyGroup.objects.filter(is_active=True).select_related("course"),
        required=False,
    )

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password")
        password_confirm = cleaned.get("password_confirm")
        if password and password_confirm and password != password_confirm:
            raise forms.ValidationError("Parollar bir-biriga mos emas.")
        email = cleaned.get("email")
        if email and User.objects.filter(email=email.strip().lower()).exists():
            raise forms.ValidationError("Bu email allaqachon ro‘yxatdan o‘tgan.")
        phone_number = cleaned.get("phone_number")
        if phone_number and User.objects.filter(phone_number=phone_number).exists():
            raise forms.ValidationError("Bu telefon raqami allaqachon ro‘yxatdan o‘tgan.")
        return cleaned


class StudentCreateView(CenterAdminRequiredMixin, FormView):
    form_class = StudentCreateForm
    template_name = "dashboard/modules/student_form.html"

    def form_valid(self, form):
        cleaned = form.cleaned_data
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    cleaned["email"],
                    cleaned["password"],
                    full_name=cleaned["full_name"],
                    phone_number=cleaned["phone_number"],
                    role=User.Role.STUDENT,
                    status=(
                        User.Status.ACTIVE
                        if cleaned["application_status"] == StudentProfile.ApplicationStatus.APPROVED
                        else User.Status.PENDING
                    ),
                )
                profile, _ = StudentProfile.objects.get_or_create(user=user)
                profile.parent_name = cleaned["parent_name"]
                profile.parent_phone = cleaned["parent_phone"]
                profile.application_status = cleaned["application_status"]
                profile.save(update_fields=("parent_name", "parent_phone", "application_status", "updated_at"))
                if cleaned["group"] and profile.application_status == StudentProfile.ApplicationStatus.APPROVED:
                    enroll_student(profile.pk, cleaned["group"].pk, self.request.user)
        except Exception as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "Yangi o‘quvchi muvaffaqiyatli yaratildi.")
        return redirect("dashboard:student-detail", pk=profile.pk)


class StudentDetailView(CenterAdminRequiredMixin, DetailView):
    model = StudentProfile
    template_name = "dashboard/modules/student_detail.html"
    context_object_name = "profile"

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        action = request.POST.get("action")
        if action not in {"approve", "reject"}:
            raise Http404("Noma’lum amal.")
        try:
            with transaction.atomic():
                review_application(
                    self.object.pk,
                    request.user,
                    approved=action == "approve",
                    note=request.POST.get("application_note", ""),
                )
        except (StudentApplicationError, PermissionDenied) as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Ariza holati yangilandi.")
        return redirect("dashboard:student-detail", pk=self.object.pk)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["enrollments"] = self.object.enrollments.select_related("course", "group").order_by("-enrolled_at")
        return context


class TeacherListView(CenterAdminRequiredMixin, SearchFilterMixin, ListView):
    model = TeacherProfile
    template_name = "dashboard/modules/teacher_list.html"
    context_object_name = "objects"
    paginate_by = 20
    search_fields = ("user__full_name", "user__email", "specialization")

    def get_queryset(self):
        return super().get_queryset().select_related("user").order_by("user__full_name")


class TeacherCreateForm(forms.Form):
    email = forms.EmailField(label="Email manzili")
    full_name = forms.CharField(label="Ism va familiya", max_length=180)
    phone_number = forms.CharField(label="Telefon raqami", max_length=20, required=False)
    password = forms.CharField(label="Parol", widget=forms.PasswordInput)
    password_confirm = forms.CharField(label="Parolni tasdiqlang", widget=forms.PasswordInput)
    specialization = forms.CharField(label="Mutaxassislik", max_length=180)
    experience_years = forms.IntegerField(label="Tajriba (yil)", min_value=0, initial=0)
    biography = forms.CharField(label="Tarjimai hol", widget=forms.Textarea, required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password") != cleaned.get("password_confirm"):
            raise forms.ValidationError("Parollar bir-biriga mos emas.")
        email = cleaned.get("email")
        if email and User.objects.filter(email=email.strip().lower()).exists():
            raise forms.ValidationError("Bu email allaqachon ro‘yxatdan o‘tgan.")
        return cleaned


class TeacherCreateView(CenterAdminRequiredMixin, FormView):
    form_class = TeacherCreateForm
    template_name = "dashboard/modules/teacher_form.html"

    def form_valid(self, form):
        cleaned = form.cleaned_data
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    cleaned["email"],
                    cleaned["password"],
                    full_name=cleaned["full_name"],
                    phone_number=cleaned["phone_number"] or None,
                    role=User.Role.TEACHER,
                    status=User.Status.ACTIVE,
                    is_staff=True,
                )
                teacher = TeacherProfile.objects.create(
                    user=user,
                    specialization=cleaned["specialization"],
                    experience_years=cleaned["experience_years"],
                    biography=cleaned["biography"],
                )
        except Exception as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "O‘qituvchi profili yaratildi.")
        return redirect("panel:teachers")


class SuperAdminRequiredMixin(CenterAdminRequiredMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        if not request.user.is_superuser:
            raise PermissionDenied("Faqat superadmin bu sahifaga kira oladi.")
        return super().dispatch(request, *args, **kwargs)


class AdminCreateForm(forms.Form):
    email = forms.EmailField(label="Email manzili")
    full_name = forms.CharField(label="Ism va familiya", max_length=180)
    phone_number = forms.CharField(label="Telefon raqami", max_length=20, required=False)
    password = forms.CharField(label="Parol", widget=forms.PasswordInput)
    password_confirm = forms.CharField(label="Parolni tasdiqlang", widget=forms.PasswordInput)

    def clean(self):
            cleaned = super().clean()
            if cleaned.get("password") != cleaned.get("password_confirm"):
                raise forms.ValidationError("Parollar bir-biriga mos emas.")
            email = cleaned.get("email")
            if email and User.objects.filter(email=email.strip().lower()).exists():
                raise forms.ValidationError("Bu email allaqachon ro‘yxatdan o‘tgan.")
            return cleaned


class AdminCreateView(SuperAdminRequiredMixin, FormView):
    form_class = AdminCreateForm
    template_name = "dashboard/modules/admin_form.html"

    def form_valid(self, form):
        cleaned = form.cleaned_data
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    cleaned["email"],
                    cleaned["password"],
                    full_name=cleaned["full_name"],
                    phone_number=cleaned["phone_number"] or None,
                    role=User.Role.ADMIN,
                    status=User.Status.ACTIVE,
                    is_staff=True,
                    is_superuser=False,
                )
        except Exception as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        messages.success(self.request, "Administrator hisobi yaratildi.")
        return redirect("panel:admins")


class AdminListView(SuperAdminRequiredMixin, SearchFilterMixin, ListView):
    model = User
    template_name = "dashboard/modules/admin_list.html"
    context_object_name = "objects"
    paginate_by = 20
    search_fields = ("full_name", "email", "phone_number")
    filter_field = "role"

    def get_queryset(self):
        return super().get_queryset().filter(role__in={User.Role.ADMIN, User.Role.SUPERADMIN}).order_by("email")


class AdminDetailView(SuperAdminRequiredMixin, DetailView):
    model = User
    template_name = "dashboard/modules/admin_detail.html"
    context_object_name = "admin_user"

    def get_queryset(self):
        return super().get_queryset().filter(role__in={User.Role.ADMIN, User.Role.SUPERADMIN})

    def post(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            raise PermissionDenied("Faollashtirish/faolsizlantirish faqat superadmin amali.")
        self.object = self.get_object()
        if self.object.pk == request.user.pk:
            messages.error(request, "O‘z hisobingizni faolsizlantira olmaysiz.")
            return redirect("panel:admin-detail", pk=self.object.pk)
        active_superadmins = User.objects.filter(
            role=User.Role.SUPERADMIN,
            is_superuser=True,
            is_active=True,
        ).exclude(pk=self.object.pk).count()
        if self.object.is_superuser and active_superadmins == 0:
            messages.error(request, "Oxirgi faol superadminni faolsizlantirish mumkin emas.")
            return redirect("panel:admin-detail", pk=self.object.pk)
        action = request.POST.get("action")
        if action not in {"activate", "deactivate"}:
            raise Http404("Noma’lum amal.")
        self.object.is_active = action == "activate"
        if not self.object.is_active:
            self.object.status = User.Status.SUSPENDED
        else:
            self.object.status = User.Status.ACTIVE
        self.object.save(update_fields=("is_active", "status", "updated_at"))
        messages.success(request, "Administrator holati yangilandi.")
        return redirect("panel:admin-detail", pk=self.object.pk)


class AuditListView(CenterAdminRequiredMixin, SearchFilterMixin, ListView):
    model = AuditEvent
    template_name = "dashboard/modules/audit_list.html"
    context_object_name = "objects"
    paginate_by = 30
    search_fields = ("event_type", "actor__full_name", "actor__email", "target_type")

    def get_queryset(self):
        return super().get_queryset().select_related("actor").order_by("-created_at")
