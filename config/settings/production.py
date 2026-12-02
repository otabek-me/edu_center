from urllib.parse import urlparse

from django.core.exceptions import ImproperlyConfigured

from .base import *
from .base import env

DEBUG = False
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must contain at least 50 characters.")
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(
    MIDDLEWARE.index("django.middleware.common.CommonMiddleware") + 1,
    "apps.common.middleware.TrustedProxyRemoteAddrMiddleware",
)

if not env("DJANGO_ALLOWED_HOSTS", default="").strip():
    raise ImproperlyConfigured("Set explicit production hosts in DJANGO_ALLOWED_HOSTS.")
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("Production requires PostgreSQL via DATABASE_URL.")
if not env("DJANGO_EMAIL_HOST", default="").strip():
    raise ImproperlyConfigured("Set a production SMTP host in DJANGO_EMAIL_HOST.")
if not DJANGO_SITE_URL.startswith("https://"):
    raise ImproperlyConfigured("Set DJANGO_SITE_URL to the public HTTPS site URL.")

media_bucket = env("DJANGO_MEDIA_BUCKET", default="").strip()
if not media_bucket:
    raise ImproperlyConfigured("Set DJANGO_MEDIA_BUCKET for private production media storage.")
media_region = env("DJANGO_MEDIA_REGION", default="us-east-1").strip()
media_endpoint = env("DJANGO_MEDIA_ENDPOINT_URL", default="").strip()
media_domain = env("DJANGO_MEDIA_CUSTOM_DOMAIN", default="").strip()

if media_endpoint:
    parsed_endpoint = urlparse(media_endpoint)
    if parsed_endpoint.scheme != "https" or not parsed_endpoint.netloc:
        raise ImproperlyConfigured("DJANGO_MEDIA_ENDPOINT_URL must use HTTPS.")
    if not media_domain:
        raise ImproperlyConfigured(
            "Set DJANGO_MEDIA_CUSTOM_DOMAIN when using a custom media endpoint."
        )
if media_domain:
    parsed_domain = urlparse(media_domain if "://" in media_domain else f"https://{media_domain}")
    if (
        parsed_domain.scheme != "https"
        or not parsed_domain.netloc
        or parsed_domain.path not in ("", "/")
        or parsed_domain.query
        or parsed_domain.fragment
    ):
        raise ImproperlyConfigured("DJANGO_MEDIA_CUSTOM_DOMAIN must be an HTTPS host.")
    media_domain = parsed_domain.netloc

media_access_key = env("AWS_ACCESS_KEY_ID", default="").strip()
media_secret_key = env("AWS_SECRET_ACCESS_KEY", default="").strip()
if bool(media_access_key) != bool(media_secret_key):
    raise ImproperlyConfigured(
        "Set both or neither of AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY."
    )

media_options = {
    "bucket_name": media_bucket,
    "region_name": media_region,
    "default_acl": None,
    "querystring_auth": True,
    "querystring_expire": 3600,
    "file_overwrite": False,
    "url_protocol": "https:",
}
if media_endpoint:
    media_options["endpoint_url"] = media_endpoint
if media_domain:
    media_options["custom_domain"] = media_domain
if media_access_key:
    media_options["access_key"] = media_access_key
    media_options["secret_key"] = media_secret_key

STORAGES = {
    **STORAGES,
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": media_options,
    },
}

if media_domain:
    media_origin = f"https://{media_domain}"
elif media_endpoint:
    endpoint = urlparse(media_endpoint)
    media_origin = f"{endpoint.scheme}://{endpoint.netloc}"
else:
    media_origin = f"https://{media_bucket}.s3.{media_region}.amazonaws.com"
image_sources = [*CONTENT_SECURITY_POLICY["DIRECTIVES"]["img-src"], media_origin]
if not media_endpoint and not media_domain and media_region == "us-east-1":
    image_sources.append(f"https://{media_bucket}.s3.amazonaws.com")
CONTENT_SECURITY_POLICY = {
    **CONTENT_SECURITY_POLICY,
    "DIRECTIVES": {
        **CONTENT_SECURITY_POLICY["DIRECTIVES"],
        "img-src": image_sources,
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "apps.common.logging.JsonLogFormatter"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": env("DJANGO_LOG_LEVEL", default="INFO"),
    },
    "loggers": {
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps": {
            "handlers": ["console"],
            "level": env("DJANGO_LOG_LEVEL", default="INFO"),
            "propagate": False,
        },
    },
}

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=31_536_000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
SMS_PROVIDER_CLASS = "apps.accounts.sms.HttpSMSProvider"
