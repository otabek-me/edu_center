from rest_framework import serializers

from apps.academics.models import Attendance, Enrollment
from apps.students.models import StudentProfile


class StudentProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)

    class Meta:
        model = StudentProfile
        fields = (
            "student_code",
            "application_status",
            "parent_name",
            "parent_phone",
            "email",
            "full_name",
            "phone_number",
        )


class EnrollmentSerializer(serializers.ModelSerializer):
    course_name = serializers.CharField(source="course.name", read_only=True)
    group_name = serializers.CharField(source="group.name", read_only=True)
    teacher_name = serializers.CharField(source="group.teacher.user.full_name", read_only=True)

    class Meta:
        model = Enrollment
        fields = (
            "id",
            "course_name",
            "group_name",
            "teacher_name",
            "status",
            "payment_status",
            "enrolled_at",
        )


class AttendanceSerializer(serializers.ModelSerializer):
    lesson_topic = serializers.CharField(source="lesson.topic", read_only=True)
    starts_at = serializers.DateTimeField(source="lesson.starts_at", read_only=True)

    class Meta:
        model = Attendance
        fields = ("lesson_topic", "starts_at", "status", "note")
