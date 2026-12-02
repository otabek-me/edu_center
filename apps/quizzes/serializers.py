from django.utils import timezone
from rest_framework import serializers

from apps.quizzes.models import (
    Answer,
    Quiz,
    QuizAttempt,
    QuizVersion,
    VersionChoice,
    VersionQuestion,
)


class VersionChoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = VersionChoice
        fields = ("id", "text", "position")


class VersionQuestionSerializer(serializers.ModelSerializer):
    choices = VersionChoiceSerializer(many=True, read_only=True)

    class Meta:
        model = VersionQuestion
        fields = ("id", "question_type", "prompt", "points", "position", "choices")


class QuizListSerializer(serializers.ModelSerializer):
    version_number = serializers.SerializerMethodField()
    duration_seconds = serializers.SerializerMethodField()

    class Meta:
        model = Quiz
        fields = (
            "id",
            "title",
            "slug",
            "description",
            "course_id",
            "version_number",
            "duration_seconds",
        )

    def _latest_version(self, obj):
        if hasattr(obj, "published_versions"):
            return obj.published_versions[0] if obj.published_versions else None
        return obj.versions.filter(published_at__lte=timezone.now()).first()

    def get_version_number(self, obj):
        version = self._latest_version(obj)
        return version.version_number if version else None

    def get_duration_seconds(self, obj):
        version = self._latest_version(obj)
        return version.duration_seconds if version else None


class QuizDetailSerializer(QuizListSerializer):
    instructions = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()

    class Meta(QuizListSerializer.Meta):
        fields = QuizListSerializer.Meta.fields + ("instructions", "questions")

    def get_instructions(self, obj):
        version = self._latest_version(obj)
        return version.instructions if version else ""

    def get_questions(self, obj):
        version = self._latest_version(obj)
        if version is None:
            return []
        return VersionQuestionSerializer(
            version.questions.prefetch_related("choices"), many=True
        ).data


class AnswerInputSerializer(serializers.Serializer):
    question_id = serializers.IntegerField(min_value=1)
    selected_choice_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, default=list
    )
    response_text = serializers.CharField(
        required=False, allow_blank=True, max_length=5000, default=""
    )

    def validate_selected_choice_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Choice IDs must not be repeated.")
        return value


class AnswerSerializer(serializers.ModelSerializer):
    selected_choice_ids = serializers.SerializerMethodField()

    class Meta:
        model = Answer
        fields = ("id", "question_id", "selected_choice_ids", "response_text", "answered_at")

    def get_selected_choice_ids(self, obj):
        return list(obj.selected_choices.values_list("pk", flat=True))


class QuizAttemptSerializer(serializers.ModelSerializer):
    quiz_id = serializers.IntegerField(source="version.quiz_id", read_only=True)
    quiz_title = serializers.CharField(source="version.quiz.title", read_only=True)
    version_number = serializers.IntegerField(source="version.version_number", read_only=True)

    class Meta:
        model = QuizAttempt
        fields = (
            "id",
            "quiz_id",
            "quiz_title",
            "version_number",
            "started_at",
            "deadline_at",
            "submitted_at",
            "status",
            "score",
            "max_score",
            "needs_review",
        )


class ResultAnswerSerializer(serializers.ModelSerializer):
    question_prompt = serializers.CharField(source="question.prompt", read_only=True)
    correct_choice_ids = serializers.SerializerMethodField()
    selected_choices = VersionChoiceSerializer(many=True, read_only=True)
    explanation = serializers.CharField(source="question.explanation", read_only=True)

    class Meta:
        model = Answer
        fields = (
            "question_id",
            "question_prompt",
            "selected_choices",
            "response_text",
            "is_correct",
            "points_awarded",
            "correct_choice_ids",
            "explanation",
        )

    def get_correct_choice_ids(self, obj):
        return list(obj.question.choices.filter(is_correct=True).values_list("pk", flat=True))


class QuizAttemptResultSerializer(QuizAttemptSerializer):
    answers = ResultAnswerSerializer(many=True, read_only=True)
    time_spent_seconds = serializers.SerializerMethodField()

    class Meta(QuizAttemptSerializer.Meta):
        fields = QuizAttemptSerializer.Meta.fields + ("time_spent_seconds", "answers")

    def get_time_spent_seconds(self, obj):
        end_time = obj.submitted_at or timezone.now()
        return max(0, int((end_time - obj.started_at).total_seconds()))


class QuizVersionAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = QuizVersion
        fields = ("id", "quiz", "version_number", "published_at")
