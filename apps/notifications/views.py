from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.notifications.models import Notification


@login_required
@require_http_methods(["GET", "POST"])
def inbox(request):
    if request.method == "POST":
        notification = get_object_or_404(
            Notification,
            pk=request.POST.get("notification_id"),
            user=request.user,
        )
        notification.mark_read()
        return redirect("notifications:inbox")

    notifications = Notification.objects.filter(user=request.user)[:100]
    return render(
        request,
        "notifications/inbox.html",
        {
            "notifications": notifications,
            "unread_count": Notification.objects.filter(
                user=request.user,
                read_at__isnull=True,
            ).count(),
        },
    )
