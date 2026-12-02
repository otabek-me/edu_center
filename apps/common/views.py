import logging

from django.core.cache import cache
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


def health_check(request):
    return JsonResponse({"status": "ok"})


@require_GET
def readiness_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        cache.set("health:readiness", "ok", timeout=10)
        if cache.get("health:readiness") != "ok":
            raise RedisError("Cache read failed.")
    except (DatabaseError, RedisError) as error:
        logger.warning("Readiness probe failed (%s).", error.__class__.__name__)
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ready"})
