import hashlib
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.module_loading import import_string

from apps.accounts.models import PhoneOTP, User

OTP_LIFETIME = timedelta(minutes=5)
MAX_OTP_ATTEMPTS = 5


class InvalidOTP(Exception):
    pass


class OTPRateLimited(Exception):
    pass


def _normalize_phone(phone_number):
    phone_number = phone_number.strip()
    if not re.fullmatch(r"\+[1-9]\d{7,14}", phone_number):
        raise InvalidOTP("Use international phone format, for example +998901234567.")
    return phone_number


def _cache_key(scope, value):
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"phone-otp:{scope}:{digest}"


def request_phone_otp(phone_number, remote_ip):
    phone_number = _normalize_phone(phone_number)
    if not cache.add(_cache_key("phone", phone_number), 1, timeout=60):
        raise OTPRateLimited("Wait before requesting another code.")
    if remote_ip:
        ip_key = _cache_key("ip", remote_ip)
        cache.add(ip_key, 0, timeout=3600)
        if cache.incr(ip_key) > 5:
            raise OTPRateLimited("Too many code requests. Try again later.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    provider_class = import_string(settings.SMS_PROVIDER_CLASS)
    provider_class().send(phone_number, f"EduCenter tasdiqlash kodi: {code}")

    now = timezone.now()
    PhoneOTP.objects.filter(phone_number=phone_number, consumed_at__isnull=True).update(
        consumed_at=now
    )
    PhoneOTP.objects.create(
        phone_number=phone_number,
        code_hash=make_password(code),
        expires_at=now + OTP_LIFETIME,
        requested_ip=remote_ip,
    )


def verify_phone_otp(phone_number, code):
    phone_number = _normalize_phone(phone_number)
    invalid_code = False
    with transaction.atomic():
        otp = (
            PhoneOTP.objects.select_for_update()
            .filter(phone_number=phone_number, consumed_at__isnull=True)
            .order_by("-created_at")
            .first()
        )
        now = timezone.now()
        if otp is None or otp.expires_at <= now:
            raise InvalidOTP("The code is invalid or has expired.")
        if otp.attempts >= MAX_OTP_ATTEMPTS:
            raise OTPRateLimited("Too many incorrect codes. Request a new code later.")
        if not check_password(code, otp.code_hash):
            otp.attempts += 1
            otp.save(update_fields=["attempts", "updated_at"])
            invalid_code = True
        else:
            otp.consumed_at = now
            otp.save(update_fields=["consumed_at", "updated_at"])
            user = User.objects.select_for_update().filter(phone_number=phone_number).first()
            if user is not None:
                user.phone_verified_at = now
                user.save(update_fields=["phone_verified_at", "updated_at"])
                if user.is_active and user.status == User.Status.ACTIVE:
                    return user

    if invalid_code:
        raise InvalidOTP("The code is invalid or has expired.")
    if user is None:
        return None
