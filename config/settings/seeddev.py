"""Seed development (SQLite) settings.

Dastlabki `db.sqlite3` faylga demo ma'lumotlarni yuklash uchun ishlatiladi.
`.env` da `DATABASE_URL` odatda Postgres bo'lgani uchun, shu qismda sozlamalar
explicitly SQLite qo'llab quvvatlab, muhitga qarab o'zgarmas holda ishlaydi.
"""

from .development import *  # noqa: F403
from .base import BASE_DIR  # noqa: F401

# Dastlabki (daftaralis) SQLite sozlovchi: .env `DATABASE_URL`'ni Postgres deb
# o'rnatganda ham, local demo bajarishida `db.sqlite3` faylini ishlatadi.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BASE_DIR / "db.sqlite3"),
    },
}

# Seed maydoni lokal sahifalarda ishlatiladi.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
AXES_ENABLED = False

# Celery ustunini dev mode'da sinxron (eager) bajarish — Redis server bo'lmasa ham ishlaydi.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
