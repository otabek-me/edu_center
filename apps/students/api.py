from rest_framework.generics import ListAPIView, RetrieveAPIView

from apps.academics.models import Attendance, Enrollment
from apps.accounts.permissions import IsApprovedStudent
from apps.students.serializers import (
    AttendanceSerializer,
    EnrollmentSerializer,
    StudentProfileSerializer,
)


class StudentProfileView(RetrieveAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = StudentProfileSerializer

    def get_object(self):
        return self.request.user.student_profile


class StudentEnrollmentsView(ListAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = EnrollmentSerializer

    def get_queryset(self):
        return (
            Enrollment.objects.filter(student=self.request.user.student_profile)
            .select_related("course", "group__teacher__user")
            .order_by("-enrolled_at")
        )


class StudentAttendanceView(ListAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = AttendanceSerializer

    def get_queryset(self):
        return (
            Attendance.objects.filter(student=self.request.user.student_profile)
            .select_related("lesson")
            .order_by("-lesson__starts_at")
        )
