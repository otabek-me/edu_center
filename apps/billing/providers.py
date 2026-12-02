import base64
import hashlib
import hmac

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from apps.billing.models import PaymentTransaction
from apps.billing.services import BillingError


def build_checkout(payment):
    if payment.provider == PaymentTransaction.Provider.PAYME:
        return _payme_checkout(payment)
    if payment.provider == PaymentTransaction.Provider.CLICK:
        return _click_checkout(payment)
    raise BillingError("No online checkout is available for this payment method.")


def validate_checkout_configuration(provider):
    if provider == PaymentTransaction.Provider.PAYME and not (
        settings.PAYME_MERCHANT_ID and settings.PAYME_MERCHANT_KEY and settings.PAYME_CHECKOUT_URL
    ):
        raise BillingError("Payme merchant credentials are not configured.")
    if provider == PaymentTransaction.Provider.CLICK and not all(
        (
            settings.CLICK_MERCHANT_ID,
            settings.CLICK_MERCHANT_USER_ID,
            settings.CLICK_SERVICE_ID,
            settings.CLICK_SECRET_KEY,
            settings.CLICK_CHECKOUT_URL,
        )
    ):
        raise BillingError("Click merchant credentials are not configured.")


def _return_url():
    return f"{settings.DJANGO_SITE_URL}{reverse('students:dashboard')}"


def _payment_return_url(payment):
    if payment.invoice.competition_registration_id:
        slug = payment.invoice.competition_registration.competition.slug
        return f"{settings.DJANGO_SITE_URL}{reverse('competitions:detail', kwargs={'slug': slug})}"
    return _return_url()


def _payme_checkout(payment):
    if not settings.PAYME_MERCHANT_ID:
        raise BillingError("Payme merchant credentials are not configured.")
    amount_tiyin = int(payment.amount * 100)
    params = (
        f"m={settings.PAYME_MERCHANT_ID};"
        f"ac.payment_id={payment.public_id};"
        f"a={amount_tiyin};"
        f"l=uz;"
        f"c={_payment_return_url(payment)};"
        "cr=860"
    )
    encoded = base64.urlsafe_b64encode(params.encode("utf-8")).decode("ascii").rstrip("=")
    return {
        "method": "GET",
        "url": f"{settings.PAYME_CHECKOUT_URL.rstrip('/')}/{encoded}",
    }


def _click_checkout(payment):
    required_settings = (
        settings.CLICK_MERCHANT_ID,
        settings.CLICK_MERCHANT_USER_ID,
        settings.CLICK_SERVICE_ID,
        settings.CLICK_SECRET_KEY,
    )
    if not all(required_settings):
        raise BillingError("Click merchant credentials are not configured.")

    amount = f"{payment.amount:.2f}"
    sign_time = timezone.localtime().strftime("%Y-%m-%d")
    transaction_id = str(payment.pk)
    signature = hashlib.md5(
        (
            f"{sign_time}{settings.CLICK_SECRET_KEY}{settings.CLICK_SERVICE_ID}"
            f"{transaction_id}{amount}"
        ).encode()
    ).hexdigest()
    fields = {
        "MERCHANT_TRANS_AMOUNT": amount,
        "MERCHANT_ID": settings.CLICK_MERCHANT_ID,
        "MERCHANT_USER_ID": settings.CLICK_MERCHANT_USER_ID,
        "MERCHANT_SERVICE_ID": settings.CLICK_SERVICE_ID,
        "MERCHANT_TRANS_ID": transaction_id,
        "MERCHANT_TRANS_NOTE": f"EduCenter invoice #{payment.invoice_id}",
        "MERCHANT_USER_EMAIL": _payment_email(payment),
        "SIGN_TIME": sign_time,
        "SIGN_STRING": signature,
        "RETURN_URL": _payment_return_url(payment),
    }
    return {
        "method": "POST",
        "url": settings.CLICK_CHECKOUT_URL,
        "fields": fields,
    }


def _payment_email(payment):
    if payment.invoice.enrollment_id:
        return payment.invoice.enrollment.student.user.email
    return payment.invoice.competition_registration.student.user.email


def valid_payme_authorization(header):
    if not settings.PAYME_MERCHANT_KEY or not header:
        return False
    scheme, separator, encoded_credentials = header.partition(" ")
    if not separator or scheme.lower() != "basic":
        return False
    try:
        credentials = base64.b64decode(encoded_credentials, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    expected = f"Paycom:{settings.PAYME_MERCHANT_KEY}"
    return hmac.compare_digest(credentials, expected)


def valid_click_signature(data, action):
    secret = settings.CLICK_SECRET_KEY
    if not secret:
        return False
    fields = (
        data.get("click_trans_id", ""),
        data.get("service_id", ""),
        secret,
        data.get("merchant_trans_id", ""),
    )
    if action == "1":
        fields += (data.get("merchant_prepare_id", ""),)
    fields += (
        data.get("amount", ""),
        action,
        data.get("sign_time", ""),
    )
    expected = hashlib.md5("".join(fields).encode("utf-8")).hexdigest()
    return hmac.compare_digest(expected, data.get("sign_string", "").lower())
