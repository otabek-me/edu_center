from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.accounts.models import User
from apps.billing.providers import build_checkout, validate_checkout_configuration
from apps.billing.services import (
    BillingError,
    create_competition_invoice,
    create_payment_attempt,
    invoice_balance,
)
from apps.competitions.models import (
    Competition,
    CompetitionRegistration,
    CompetitionResult,
)
from apps.competitions.services import CompetitionServiceError, register_student
from apps.quizzes.models import QuizAttempt
from apps.students.models import StudentProfile


def _published_competitions():
    return (
        Competition.objects.filter(status=Competition.Status.PUBLISHED)
        .annotate(
            registered_count=Count(
                "registrations",
                filter=Q(registrations__status=CompetitionRegistration.Status.REGISTERED),
            )
        )
        .select_related("quiz_version__quiz")
    )


def competition_list(request):
    competitions = _published_competitions()
    return render(request, "public/competitions.html", {"competitions": competitions})


@require_http_methods(["GET", "POST"])
def competition_detail(request, slug):
    competition = get_object_or_404(_published_competitions(), slug=slug)
    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.info(request, "Musobaqaga yozilish uchun avval tizimga kiring.")
            return redirect("account_login")
        if competition.entry_fee > 0:
            try:
                invoice, created = create_competition_invoice(competition.pk, request.user)
                provider = request.POST.get("provider")
                if provider:
                    validate_checkout_configuration(provider)
                    payment, _ = create_payment_attempt(
                        invoice.pk,
                        provider,
                        request.user,
                        request.POST.get("amount"),
                    )
                    checkout = build_checkout(payment)
                    if checkout["method"] == "GET":
                        return redirect(checkout["url"])
                    return render(request, "billing/click_checkout.html", {"checkout": checkout})
            except (PermissionDenied, CompetitionServiceError, BillingError) as error:
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    "To‘lov uchun hisob yaratildi." if created else "To‘lov hisobingiz topildi.",
                )
            return redirect("competitions:detail", slug=competition.slug)
        try:
            _, created = register_student(competition.pk, request.user)
        except PermissionDenied as error:
            messages.error(request, str(error))
        except CompetitionServiceError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request,
                "Musobaqaga muvaffaqiyatli yozildingiz."
                if created
                else "Siz ushbu musobaqaga avval yozilgansiz.",
            )
        return redirect("competitions:detail", slug=competition.slug)

    profile = None
    registration = None
    if request.user.is_authenticated and request.user.role == User.Role.STUDENT:
        profile = getattr(request.user, "student_profile", None)
        if profile:
            registration = competition.registrations.filter(student=profile).first()
    now = timezone.now()
    reserved_count = competition.registrations.filter(
        status__in=(
            CompetitionRegistration.Status.REGISTERED,
            CompetitionRegistration.Status.PENDING_PAYMENT,
        )
    ).count()
    can_register = bool(
        profile
        and request.user.status == User.Status.ACTIVE
        and request.user.is_active
        and profile.application_status == StudentProfile.ApplicationStatus.APPROVED
        and not registration
        and now < competition.registration_deadline
        and now < competition.starts_at
        and (competition.max_participants is None or reserved_count < competition.max_participants)
    )
    invoice = None
    amount_due = None
    if registration and registration.status == CompetitionRegistration.Status.PENDING_PAYMENT:
        invoice = getattr(registration, "invoice", None)
        if invoice:
            amount_due = invoice_balance(invoice)
    quiz_course = competition.quiz_version.quiz.course
    if can_register and quiz_course:
        from apps.academics.models import Enrollment

        can_register = bool(
            quiz_course.is_active
            and quiz_course.status == "published"
            and Enrollment.objects.filter(
                student=profile,
                course=quiz_course,
                status=Enrollment.Status.ACTIVE,
            ).exists()
        )
    leaderboard = ()
    has_active_attempt = bool(
        registration
        and registration.attempts.filter(status=QuizAttempt.Status.IN_PROGRESS).exists()
    )
    if competition.results_published_at and competition.leaderboard_enabled:
        leaderboard = (
            CompetitionResult.objects.filter(registration__competition=competition)
            .select_related("registration__student__user")
            .order_by("rank")
        )
    return render(
        request,
        "public/competition_detail.html",
        {
            "competition": competition,
            "registration": registration,
            "invoice": invoice,
            "amount_due": amount_due,
            "can_register": can_register,
            "has_active_attempt": has_active_attempt,
            "leaderboard": leaderboard,
            "now": now,
        },
    )


@login_required
def take_competition(request, competition_id):
    user = request.user
    if (
        user.role != User.Role.STUDENT
        or user.status != User.Status.ACTIVE
        or not user.is_active
        or not StudentProfile.objects.filter(
            user=user,
            application_status=StudentProfile.ApplicationStatus.APPROVED,
        ).exists()
    ):
        raise PermissionDenied("Only approved students can take part in competitions.")
    now = timezone.now()
    competition = get_object_or_404(
        Competition.objects.filter(
            status=Competition.Status.PUBLISHED,
            registrations__student=user.student_profile,
            registrations__status=CompetitionRegistration.Status.REGISTERED,
        ).select_related("quiz_version__quiz"),
        pk=competition_id,
    )
    is_open = competition.starts_at <= now < competition.ends_at
    has_active_attempt = competition.registrations.filter(
        student=user.student_profile,
        attempts__status=QuizAttempt.Status.IN_PROGRESS,
    ).exists()
    if not (is_open or has_active_attempt):
        raise PermissionDenied("The competition is not currently accepting attempts.")
    return render(
        request,
        "quizzes/take.html",
        {
            "quiz": competition.quiz_version.quiz,
            "competition": competition,
        },
    )
