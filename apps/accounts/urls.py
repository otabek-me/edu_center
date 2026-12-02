from django.urls import path

from apps.accounts.views import profile

app_name = "accounts"

urlpatterns = [
    path("profile/", profile, name="profile"),
]
