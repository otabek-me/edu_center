from decimal import Decimal

from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce

from apps.students.models import StudentProfile


def leaderboard_entries(limit=100):
    students = (
        StudentProfile.objects.filter(
            application_status=StudentProfile.ApplicationStatus.APPROVED,
            user__status="active",
            user__is_active=True,
            student_code__isnull=False,
        )
        .annotate(
            total_points=Coalesce(
                Sum("point_transactions__points"),
                Value(Decimal("0.00")),
                output_field=DecimalField(max_digits=12, decimal_places=2),
            )
        )
        .filter(total_points__gt=0)
        .order_by("-total_points", "student_code", "pk")
        .values("student_code", "total_points")[:limit]
    )
    return [
        {
            "rank": rank,
            "student_code": student["student_code"],
            "points": student["total_points"],
        }
        for rank, student in enumerate(students, start=1)
    ]
