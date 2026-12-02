from django.urls import path

from apps.students.api import (
    StudentAttendanceView,
    StudentEnrollmentsView,
    StudentProfileView,
)

app_name = "students_api"

urlpatterns = [
    path("me/", StudentProfileView.as_view(), name="profile"),
    path("me/enrollments/", StudentEnrollmentsView.as_view(), name="enrollments"),
    path("me/attendance/", StudentAttendanceView.as_view(), name="attendance"),
]
