from django.contrib import admin
from django.urls import include, path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.common.views import health_check, readiness_check

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.content.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("accounts/", include("allauth.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("panel/", include("apps.dashboard.urls", namespace="panel")),
    path("students/", include("apps.students.urls")),
    path("quizzes/", include("apps.quizzes.urls")),
    path("competitions/", include("apps.competitions.urls")),
    path("", include("apps.rankings.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("api/v1/auth/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/v1/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/v1/auth/", include("apps.accounts.api_urls")),
    path("api/v1/students/", include("apps.students.api_urls")),
    path("api/v1/quizzes/", include("apps.quizzes.api_urls")),
    path("api/v1/competitions/", include("apps.competitions.api_urls")),
    path("api/v1/rankings/", include("apps.rankings.api_urls")),
    path("api/v1/notifications/", include("apps.notifications.api_urls")),
    path("api/v1/billing/", include("apps.billing.api_urls")),
    path("health/", health_check, name="health"),
    path("ready/", readiness_check, name="readiness"),
]
