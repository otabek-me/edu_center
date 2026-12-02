from django.urls import path

from apps.notifications.api import (
    MarkNotificationReadView,
    NotificationListView,
    UnreadNotificationCountView,
)

app_name = "notifications_api"

urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("unread-count/", UnreadNotificationCountView.as_view(), name="unread-count"),
    path("<int:notification_id>/read/", MarkNotificationReadView.as_view(), name="mark-read"),
]
