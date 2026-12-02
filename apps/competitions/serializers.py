from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.competitions.models import Competition, CompetitionRegistration, CompetitionResult
from apps.quizzes.serializers import QuizAttemptSerializer, VersionQuestionSerializer
from apps.students.models import StudentProfile


class CompetitionListSerializer(serializers.ModelSerializer):
    quiz_title = serializers.CharField(source="quiz_version.quiz.title", read_only=True)
    quiz_version_number = serializers.IntegerField(
        source="quiz_version.version_number", read_only=True
    )
    registered_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Competition
        fields = (
            "id",
            "title",
            "slug",
            "description",
            "category",
            "quiz_title",
            "quiz_version_number",
            "starts_at",
            "ends_at",
            "registration_deadline",
            "max_participants",
            "entry_fee",
            "registered_count",
            "leaderboard_enabled",
            "results_published_at",
        )


class CompetitionDetailSerializer(CompetitionListSerializer):
    rules = serializers.CharField(read_only=True)
    registration_status = serializers.SerializerMethodField()
    can_register = serializers.SerializerMethodField()

    class Meta(CompetitionListSerializer.Meta):
        fields = CompetitionListSerializer.Meta.fields + (
            "rules",
            "registration_status",
            "can_register",
        )

    def get_registration_status(self, obj):
        student = self._student_profile()
        if student is None:
            return None
        registration = obj.registrations.filter(student=student).first()
        return registration.status if registration else None

    def get_can_register(self, obj):
        student = self._student_profile()
        if student is None or obj.status != Competition.Status.PUBLISHED:
            return False
        if obj.registrations.filter(student=student).exists():
            return False
        now = timezone.now()
        if now >= obj.registration_deadline or now >= obj.starts_at:
            return False
        reserved_count = obj.registrations.filter(
            status__in=(
                CompetitionRegistration.Status.REGISTERED,
                CompetitionRegistration.Status.PENDING_PAYMENT,
            )
        ).count()
        if obj.max_participants is not None and reserved_count >= obj.max_participants:
            return False
        if obj.quiz_version.quiz.course_id:
            from apps.academics.models import Enrollment

            course = obj.quiz_version.quiz.course
            return bool(
                course.is_active
                and course.status == "published"
                and Enrollment.objects.filter(
                    student=student,
                    course=course,
                    status=Enrollment.Status.ACTIVE,
                ).exists()
            )
        return True

    def _student_profile(self):
        request = self.context.get("request")
        if (
            request is None
            or not request.user.is_authenticated
            or request.user.role != User.Role.STUDENT
            or request.user.status != User.Status.ACTIVE
            or not request.user.is_active
            or not hasattr(request.user, "student_profile")
        ):
            return None
        student = request.user.student_profile
        if student.application_status != StudentProfile.ApplicationStatus.APPROVED:
            return None
        return student


class CompetitionQuizSerializer(serializers.Serializer):
    title = serializers.CharField(source="quiz.title", read_only=True)
    description = serializers.CharField(source="quiz.description", read_only=True)
    version_number = serializers.IntegerField(read_only=True)
    duration_seconds = serializers.IntegerField(read_only=True)
    questions = serializers.SerializerMethodField()

    def get_questions(self, obj):
        return VersionQuestionSerializer(
            obj.questions.all().prefetch_related("choices"),
            many=True,
        ).data


class CompetitionAttemptStateSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    latest_attempt = QuizAttemptSerializer(allow_null=True)
    attempts_used = serializers.IntegerField()
    attempt_limit = serializers.IntegerField()
    can_start = serializers.BooleanField()


class CompetitionRegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompetitionRegistration
        fields = ("id", "status", "registered_at")
        read_only_fields = fields


class CompetitionResultSerializer(serializers.ModelSerializer):
    student_name = serializers.SerializerMethodField()

    class Meta:
        model = CompetitionResult
        fields = (
            "rank",
            "student_name",
            "score",
            "max_score",
            "elapsed_seconds",
            "passed",
        )

    def get_student_name(self, obj):
        return obj.registration.student.user.full_name or obj.registration.student.student_code
