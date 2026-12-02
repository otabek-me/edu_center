from django.urls import path

from apps.notifications.views import inbox

app_name = "notifications"

urlpatterns = [
    path("", inbox, name="inbox"),
]
