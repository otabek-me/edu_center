import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.notifications.models import Notification
from apps.notifications.services import create_notification, notify_badge_awarded
from apps.notifications.tasks import send_notification_email_task
from apps.rankings.models import Badge, StudentBadge


@pytest.fixture
def notification_users(db):
    return [
        User.objects.create_user(
            "notification-one@example.com",
            "safe-test-password",
            status=User.Status.ACTIVE,
        ),
        User.objects.create_user(
            "notification-two@example.com",
            "safe-test-password",
            status=User.Status.ACTIVE,
        ),
    ]


@pytest.mark.django_db
def test_notification_creation_is_idempotent_and_queues_email_after_commit(
    notification_users, monkeypatch
):
    user = notification_users[0]
    callbacks = []
    queued_ids = []
    monkeypatch.setattr("apps.notifications.services.transaction.on_commit", callbacks.append)
    monkeypatch.setattr(
        "apps.notifications.services.send_notification_email_task.delay",
        queued_ids.append,
    )

    notification, created = create_notification(
        user,
        Notification.Kind.QUIZ_RESULT,
        "Test natijasi",
        "Natijangiz tayyor.",
        "quiz-attempt:1:result",
        "/students/dashboard/",
    )
    duplicate, duplicate_created = create_notification(
        user,
        Notification.Kind.QUIZ_RESULT,
        "Boshqa sarlavha",
        "Boshqa matn.",
        "quiz-attempt:1:result",
        "/students/dashboard/",
    )

    assert created is True
    assert duplicate_created is False
    assert duplicate.pk == notification.pk
    assert Notification.objects.filter(user=user).count() == 1
    assert len(callbacks) == 1
    callbacks[0]()
    assert queued_ids == [notification.pk]


@pytest.mark.django_db
def test_notification_email_sends_once_and_contains_public_url(notification_users, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.DEFAULT_FROM_EMAIL = "notifications@example.com"
    settings.DJANGO_SITE_URL = "https://educenter.example"
    notification = Notification.objects.create(
        user=notification_users[0],
        kind=Notification.Kind.APPLICATION_STATUS,
        title="Ariza holati",
        message="Arizangiz tasdiqlandi.",
        target_url="/students/dashboard/",
        dedupe_key="application:1:approved",
    )

    assert send_notification_email_task.run(notification.pk) is True
    notification.refresh_from_db()
    assert notification.email_sent_at is not None
    assert mail.outbox[0].to == [notification_users[0].email]
    assert "https://educenter.example/students/dashboard/" in mail.outbox[0].body
    assert send_notification_email_task.run(notification.pk) is False
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_notification_api_is_user_scoped_and_can_mark_read(notification_users):
    own = Notification.objects.create(
        user=notification_users[0],
        kind=Notification.Kind.QUIZ_RESULT,
        title="Mening natijam",
        message="Natijangiz tayyor.",
        dedupe_key="quiz:own",
    )
    other = Notification.objects.create(
        user=notification_users[1],
        kind=Notification.Kind.QUIZ_RESULT,
        title="Boshqa natija",
        message="Boshqa foydalanuvchining xabari.",
        dedupe_key="quiz:other",
    )
    client = APIClient()
    client.force_authenticate(notification_users[0])

    listing = client.get(reverse("notifications_api:list"))
    assert listing.status_code == 200
    assert [item["id"] for item in listing.data] == [own.pk]
    assert client.get(reverse("notifications_api:unread-count")).data == {"unread_count": 1}

    marked = client.post(reverse("notifications_api:mark-read", args=[own.pk]))
    assert marked.status_code == 200
    assert marked.data["read_at"] is not None
    assert client.get(reverse("notifications_api:unread-count")).data == {"unread_count": 0}
    assert client.post(reverse("notifications_api:mark-read", args=[other.pk])).status_code == 404


@pytest.mark.django_db
def test_notification_rejects_external_target_url(notification_users):
    with pytest.raises(ValidationError, match="local paths"):
        create_notification(
            notification_users[0],
            Notification.Kind.QUIZ_RESULT,
            "Test natijasi",
            "Natijangiz tayyor.",
            "quiz:external",
            "//example.com",
        )


@pytest.mark.django_db
def test_notification_inbox_can_mark_only_owned_notifications_read(notification_users, client):
    own = Notification.objects.create(
        user=notification_users[0],
        kind=Notification.Kind.APPLICATION_STATUS,
        title="Ariza holati",
        message="Arizangiz tasdiqlandi.",
        dedupe_key="application:own",
    )
    other = Notification.objects.create(
        user=notification_users[1],
        kind=Notification.Kind.APPLICATION_STATUS,
        title="Boshqa ariza",
        message="Boshqa foydalanuvchining arizasi.",
        dedupe_key="application:other",
    )
    client.force_login(notification_users[0])

    response = client.get(reverse("notifications:inbox"))

    assert response.status_code == 200
    assert b"Ariza holati" in response.content
    assert b"Boshqa ariza" not in response.content
    assert (
        client.post(
            reverse("notifications:inbox"),
            {"notification_id": other.pk},
        ).status_code
        == 404
    )
    response = client.post(
        reverse("notifications:inbox"),
        {"notification_id": own.pk},
    )
    assert response.status_code == 302
    own.refresh_from_db()
    assert own.read_at is not None


@pytest.mark.django_db
def test_badge_award_creates_an_in_app_notification(notification_users):
    user = notification_users[0]
    badge = Badge.objects.create(
        name="First steps",
        slug="first-steps",
        description="A first learning milestone.",
    )
    award = StudentBadge.objects.create(student=user.student_profile, badge=badge)

    notification, created = notify_badge_awarded(award)

    assert created is True
    assert notification.user == user
    assert notification.kind == Notification.Kind.BADGE_AWARDED
