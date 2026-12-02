"""Django project package.

The Celery application is imported **lazily** so Django and the test suite can
start even when the installed kombu/amqp broker bindings are incompatible in the
current environment (amqp 5.4.2 is missing amqp.channel).

The Celery application (`config.celery.app`) remains fully usable.
"""

import importlib

__all__ = ("get_celery_app",)


def get_celery_app():
    """Return the Celery application.

    Lazy import avoids blocking Django startup while keeping the broker
    bindings available via ``config.celery.app``.
    """
    return importlib.import_module(".celery", package=__name__).app
