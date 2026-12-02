from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.response import Response
from rest_framework.status import HTTP_410_GONE
from rest_framework.views import APIView

from apps.accounts.permissions import IsApprovedStudent
from apps.quizzes.models import QuizAttempt
from apps.quizzes.selectors import available_quizzes
from apps.quizzes.serializers import (
    AnswerInputSerializer,
    AnswerSerializer,
    QuizAttemptResultSerializer,
    QuizAttemptSerializer,
    QuizDetailSerializer,
    QuizListSerializer,
)
from apps.quizzes.services import QuizServiceError, save_answer, start_attempt, submit_attempt


class QuizListView(ListAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = QuizListSerializer

    def get_queryset(self):
        return available_quizzes(self.request.user)


class QuizDetailView(RetrieveAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = QuizDetailSerializer

    def get_queryset(self):
        return available_quizzes(self.request.user)


class QuizAttemptStartView(APIView):
    permission_classes = (IsApprovedStudent,)

    def get(self, request, quiz_id):
        quiz = get_object_or_404(available_quizzes(request.user), pk=quiz_id)
        student = request.user.student_profile
        latest_version = quiz.published_versions[0]
        attempts = QuizAttempt.objects.filter(
            student=student,
            version__quiz=quiz,
            competition_registration__isnull=True,
        )
        latest_attempt = attempts.select_related("version__quiz").first()
        attempts_used = attempts.count()
        has_active_attempt = attempts.filter(status=QuizAttempt.Status.IN_PROGRESS).exists()
        return Response(
            {
                "latest_attempt": (
                    QuizAttemptSerializer(latest_attempt).data if latest_attempt else None
                ),
                "attempts_used": attempts_used,
                "attempt_limit": latest_version.attempt_limit,
                "can_start": has_active_attempt or attempts_used < latest_version.attempt_limit,
            }
        )

    def post(self, request, quiz_id):
        try:
            attempt = start_attempt(quiz_id, request.user)
        except QuizServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(QuizAttemptSerializer(attempt).data, status=201)


class QuizAttemptAnswerView(APIView):
    permission_classes = (IsApprovedStudent,)

    def get(self, request, attempt_id):
        attempt = get_object_or_404(
            QuizAttempt.objects.filter(student=request.user.student_profile), pk=attempt_id
        )
        answers = attempt.answers.prefetch_related("selected_choices")
        return Response(AnswerSerializer(answers, many=True).data)

    def put(self, request, attempt_id):
        attempt = get_object_or_404(
            QuizAttempt.objects.filter(student=request.user.student_profile), pk=attempt_id
        )
        serializer = AnswerInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            answer = save_answer(
                attempt.pk,
                serializer.validated_data["question_id"],
                serializer.validated_data["selected_choice_ids"],
                serializer.validated_data["response_text"],
                request.user,
            )
        except QuizServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        if answer is None:
            return Response(
                {"detail": "The deadline passed; the attempt was submitted."},
                status=HTTP_410_GONE,
            )
        return Response(AnswerSerializer(answer).data)


class QuizAttemptSubmitView(APIView):
    permission_classes = (IsApprovedStudent,)

    def post(self, request, attempt_id):
        attempt = get_object_or_404(
            QuizAttempt.objects.filter(student=request.user.student_profile),
            pk=attempt_id,
        )
        try:
            attempt = submit_attempt(attempt.pk, request.user)
        except QuizServiceError as error:
            raise ValidationError({"detail": str(error)}) from error
        return Response(QuizAttemptSerializer(attempt).data)


class QuizAttemptResultView(RetrieveAPIView):
    permission_classes = (IsApprovedStudent,)
    serializer_class = QuizAttemptResultSerializer

    def get_object(self):
        attempt = get_object_or_404(
            QuizAttempt.objects.filter(student=self.request.user.student_profile)
            .select_related("version__quiz")
            .prefetch_related("answers__selected_choices", "answers__question__choices"),
            pk=self.kwargs["attempt_id"],
        )
        if attempt.status == QuizAttempt.Status.IN_PROGRESS:
            raise NotFound("The result is available after the attempt is submitted.")
        return attempt
