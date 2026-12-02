from django.urls import path

from apps.rankings.views import leaderboard, verify_certificate

app_name = "rankings"

urlpatterns = [
    path("leaderboard/", leaderboard, name="leaderboard"),
    path("certificates/<uuid:code>/", verify_certificate, name="certificate"),
]
