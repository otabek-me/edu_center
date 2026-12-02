from django.db.models import Prefetch, Q
from django.utils import timezone

from apps.academics.models import Enrollment
from apps.quizzes.models import Quiz, QuizVersion


def available_quizzes(user):
    published_versions = QuizVersion.objects.filter(published_at__lte=timezone.now()).order_by(
        "-version_number"
    )
    return (
        Quiz.objects.filter(status=Quiz.Status.PUBLISHED, is_active=True)
        .filter(
            Q(course__isnull=True)
            | Q(
                course__is_active=True,
                course__status="published",
                course__enrollments__student__user=user,
                course__enrollments__status=Enrollment.Status.ACTIVE,
            )
        )
        .filter(versions__published_at__lte=timezone.now())
        .select_related("course")
        .prefetch_related(
            Prefetch("versions", queryset=published_versions, to_attr="published_versions")
        )
        .distinct()
    )
