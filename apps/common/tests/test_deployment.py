import json
import logging

import pytest
from django.http import JsonResponse
from django.test import RequestFactory
from redis.exceptions import RedisError

from apps.common.logging import JsonLogFormatter
from apps.common.middleware import TrustedProxyRemoteAddrMiddleware


def test_json_log_formatter_emits_structured_event():
    record = logging.LogRecord(
        "apps.billing",
        logging.INFO,
        __file__,
        1,
        "Payment %s",
        ("verified",),
        None,
    )

    event = json.loads(JsonLogFormatter().format(record))

    assert event["level"] == "INFO"
    assert event["logger"] == "apps.billing"
    assert event["message"] == "Payment verified"
    assert event["timestamp"].endswith("+00:00")


@pytest.mark.django_db
def test_readiness_probe_checks_database_and_cache(client):
    response = client.get("/ready/")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


@pytest.mark.django_db
def test_readiness_probe_returns_unavailable_when_cache_fails(client, monkeypatch):
    def fail_cache_read(*args, **kwargs):
        raise RedisError("cache unavailable")

    monkeypatch.setattr("apps.common.views.cache.get", fail_cache_read)

    response = client.get("/ready/")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_trusted_proxy_middleware_sets_client_address_from_forwarded_chain():
    request = RequestFactory().get(
        "/",
        HTTP_X_FORWARDED_FOR="203.0.113.12, 10.0.0.2",
    )
    request.META["REMOTE_ADDR"] = "172.20.0.3"
    middleware = TrustedProxyRemoteAddrMiddleware(
        lambda req: JsonResponse({"remote_addr": req.META["REMOTE_ADDR"]})
    )

    response = middleware(request)

    assert json.loads(response.content) == {"remote_addr": "203.0.113.12"}
