from django.urls import path

from apps.rankings.api import GlobalLeaderboardView

app_name = "rankings_api"

urlpatterns = [
    path("leaderboard/", GlobalLeaderboardView.as_view(), name="leaderboard"),
]
