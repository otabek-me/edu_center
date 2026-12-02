import json
import logging
from urllib.request import Request, urlopen

from django.conf import settings

logger = logging.getLogger(__name__)


class ConsoleSMSProvider:
    def send(self, phone_number, message):
        logger.info("Development SMS to %s: %s", phone_number, message)


class HttpSMSProvider:
    def send(self, phone_number, message):
        if not settings.SMS_API_URL or not settings.SMS_API_TOKEN:
            raise RuntimeError("SMS_API_URL and SMS_API_TOKEN are required for SMS delivery.")
        payload = json.dumps(
            {
                "sender_id": settings.SMS_SENDER_ID,
                "recipient": phone_number,
                "message": message,
            }
        ).encode("utf-8")
        request = Request(
            settings.SMS_API_URL,
            data=payload,
            headers={
                "Authorization": f"Bearer {settings.SMS_API_TOKEN}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=10) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"SMS provider returned HTTP {response.status}.")
