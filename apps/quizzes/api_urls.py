from django.urls import path

from apps.quizzes.api import (
    QuizAttemptAnswerView,
    QuizAttemptResultView,
    QuizAttemptStartView,
    QuizAttemptSubmitView,
    QuizDetailView,
    QuizListView,
)

app_name = "quizzes_api"

urlpatterns = [
    path("", QuizListView.as_view(), name="list"),
    path("<int:pk>/", QuizDetailView.as_view(), name="detail"),
    path("<int:quiz_id>/attempts/", QuizAttemptStartView.as_view(), name="start-attempt"),
    path("attempts/<int:attempt_id>/answers/", QuizAttemptAnswerView.as_view(), name="answer"),
    path("attempts/<int:attempt_id>/submit/", QuizAttemptSubmitView.as_view(), name="submit"),
    path("attempts/<int:attempt_id>/result/", QuizAttemptResultView.as_view(), name="result"),
]
