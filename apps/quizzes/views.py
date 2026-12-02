from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, render

from apps.accounts.models import User
from apps.quizzes.selectors import available_quizzes
from apps.students.models import StudentProfile


@login_required
def take_quiz(request, quiz_id):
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
        raise PermissionDenied("Only approved students can take quizzes.")
    quiz = get_object_or_404(available_quizzes(user), pk=quiz_id)
    return render(request, "quizzes/take.html", {"quiz": quiz})
