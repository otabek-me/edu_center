from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.urls import reverse

from apps.notifications.models import Notification
from apps.notifications.tasks import send_notification_email_task


@transaction.atomic
def create_notification(user, kind, title, message, dedupe_key, target_url=""):
    if target_url and (not target_url.startswith("/") or target_url.startswith("//")):
        raise ValidationError({"target_url": "Notification links must be local paths."})
    notification, created = Notification.objects.get_or_create(
        user=user,
        dedupe_key=dedupe_key,
        defaults={
            "kind": kind,
            "title": title,
            "message": message,
            "target_url": target_url,
        },
    )
    if created:
        transaction.on_commit(
            lambda notification_id=notification.pk: send_notification_email_task.delay(
                notification_id
            )
        )
    return notification, created


def notify_application_status(profile, approved):
    status_text = "tasdiqlandi" if approved else "rad etildi"
    return create_notification(
        user=profile.user,
        kind=Notification.Kind.APPLICATION_STATUS,
        title="O‘quvchi arizasi bo‘yicha qaror",
        message=f"O‘quv markaziga topshirgan arizangiz {status_text}.",
        dedupe_key=f"student-application:{profile.pk}:{profile.application_status}",
        target_url=reverse("students:dashboard"),
    )


def notify_quiz_result(attempt):
    if attempt.competition_registration_id is not None or attempt.needs_review:
        return None
    return create_notification(
        user=attempt.student.user,
        kind=Notification.Kind.QUIZ_RESULT,
        title="Test natijasi tayyor",
        message=f"Test natijangiz: {attempt.score} / {attempt.max_score} ball.",
        dedupe_key=f"quiz-attempt:{attempt.pk}:result",
        target_url=reverse("students:dashboard"),
    )


def notify_competition_registration(registration):
    competition = registration.competition
    return create_notification(
        user=registration.student.user,
        kind=Notification.Kind.COMPETITION_REGISTRATION,
        title="Musobaqaga ro‘yxatdan o‘tdingiz",
        message=f"“{competition.title}” musobaqasiga ro‘yxatdan o‘tishingiz qabul qilindi.",
        dedupe_key=f"competition-registration:{registration.pk}:registered",
        target_url=reverse("competitions:detail", kwargs={"slug": competition.slug}),
    )


def notify_competition_result(result, certificate=None):
    competition = result.registration.competition
    if certificate:
        target_url = reverse(
            "rankings:certificate",
            kwargs={"code": certificate.verification_code},
        )
        message = (
            f"“{competition.title}” musobaqasidagi natijangiz: {result.score} ball, "
            f"{result.rank}-o‘rin. Sertifikatingiz tayyor."
        )
    else:
        target_url = reverse("competitions:detail", kwargs={"slug": competition.slug})
        message = (
            f"“{competition.title}” musobaqasidagi natijangiz: {result.score} ball, "
            f"{result.rank}-o‘rin."
        )
    return create_notification(
        user=result.registration.student.user,
        kind=Notification.Kind.COMPETITION_RESULT,
        title="Musobaqa natijalari e’lon qilindi",
        message=message,
        dedupe_key=f"competition-result:{result.pk}:published",
        target_url=target_url,
    )


def notify_badge_awarded(award):
    return create_notification(
        user=award.student.user,
        kind=Notification.Kind.BADGE_AWARDED,
        title="Yangi nishon oldingiz",
        message=f"“{award.badge.name}” nishoni sizga berildi.",
        dedupe_key=f"student-badge:{award.pk}:awarded",
        target_url=reverse("students:dashboard"),
    )


def notify_payment_received(payment_id):
    from apps.billing.models import PaymentTransaction

    payment = PaymentTransaction.objects.select_related(
        "invoice__enrollment__student__user",
        "invoice__competition_registration__student__user",
    ).get(pk=payment_id)
    if payment.invoice.enrollment_id:
        user = payment.invoice.enrollment.student.user
    else:
        user = payment.invoice.competition_registration.student.user
    paid = payment.invoice.payments.filter(status=PaymentTransaction.Status.SUCCEEDED).aggregate(
        total=models.Sum("amount")
    )["total"] or Decimal("0.00")
    balance = max(payment.invoice.amount - paid, Decimal("0.00"))
    if balance:
        message = (
            f"{payment.amount} {payment.currency} to‘lovi qabul qilindi. "
            f"Qolgan summa: {balance} {payment.currency}."
        )
    else:
        message = (
            f"{payment.amount} {payment.currency} to‘lovi qabul qilindi. Hisob to‘liq yopildi."
        )
    return create_notification(
        user=user,
        kind=Notification.Kind.PAYMENT_STATUS,
        title="To‘lov qabul qilindi",
        message=message,
        dedupe_key=f"billing-payment:{payment.pk}:received",
        target_url=reverse("students:dashboard"),
    )


from decimal import Decimal
