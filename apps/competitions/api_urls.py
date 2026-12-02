from django.urls import path

from apps.competitions.api import (
    CompetitionAttemptStartView,
    CompetitionAttemptStateView,
    CompetitionDetailView,
    CompetitionLeaderboardView,
    CompetitionListView,
    CompetitionQuizView,
    CompetitionRegistrationView,
)

app_name = "competitions_api"

urlpatterns = [
    path("", CompetitionListView.as_view(), name="list"),
    path("<slug:slug>/", CompetitionDetailView.as_view(), name="detail"),
    path("<slug:slug>/leaderboard/", CompetitionLeaderboardView.as_view(), name="leaderboard"),
    path("<int:competition_id>/register/", CompetitionRegistrationView.as_view(), name="register"),
    path(
        "<int:competition_id>/attempts/",
        CompetitionAttemptStartView.as_view(),
        name="start-attempt",
    ),
    path(
        "<int:competition_id>/state/",
        CompetitionAttemptStateView.as_view(),
        name="attempt-state",
    ),
    path("<int:competition_id>/quiz/", CompetitionQuizView.as_view(), name="quiz"),
]
