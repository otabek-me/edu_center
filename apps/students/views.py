from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.shortcuts import render

from apps.academics.models import Attendance, Enrollment
from apps.accounts.models import User
from apps.competitions.models import Competition, CompetitionRegistration
from apps.notifications.models import Notification
from apps.quizzes.selectors import available_quizzes
from apps.rankings.models import Certificate, PointTransaction, StudentBadge
from apps.students.models import StudentProfile


@login_required
def dashboard(request):
    user = request.user
    if user.role != User.Role.STUDENT:
        raise PermissionDenied("Student dashboard is only available to students.")
    profile = user.student_profile
    enrollments = (
        Enrollment.objects.filter(student=profile)
        .select_related("course", "group__teacher__user")
        .order_by("-enrolled_at")
    )
    attendance = (
        Attendance.objects.filter(student=profile)
        .select_related("lesson")
        .order_by("-lesson__starts_at")[:10]
    )
    quizzes = (
        available_quizzes(user)
        if profile.application_status == StudentProfile.ApplicationStatus.APPROVED
        else ()
    )
    competitions = Competition.objects.filter(
        status=Competition.Status.PUBLISHED,
        registrations__student=profile,
        registrations__status=CompetitionRegistration.Status.REGISTERED,
    ).order_by("starts_at")[:5]
    points = (
        PointTransaction.objects.filter(student=profile).aggregate(total=Sum("points"))["total"]
        or 0
    )
    badges = (
        StudentBadge.objects.filter(student=profile, badge__is_active=True)
        .select_related("badge")
        .order_by("-awarded_at")
    )
    certificates = (
        Certificate.objects.filter(competition_result__registration__student=profile)
        .select_related("competition_result__registration__competition")
        .order_by("-issued_at")
    )
    notifications = Notification.objects.filter(user=user)[:5]
    unread_notifications = Notification.objects.filter(
        user=user,
        read_at__isnull=True,
    ).count()
    return render(
        request,
        "students/dashboard.html",
        {
            "profile": profile,
            "enrollments": enrollments,
            "attendance": attendance,
            "quizzes": quizzes,
            "competitions": competitions,
            "points": points,
            "badges": badges,
            "certificates": certificates,
            "notifications": notifications,
            "unread_notifications": unread_notifications,
        },
    )
