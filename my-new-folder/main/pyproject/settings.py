"""GBMS (Gharbhanda Management System) settings.

Secure by default: secrets / hosts come from environment variables.
See .env.example for the list of variables.
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


PRODUCTION = os.environ.get("GBMS_ENV", "development") == "production"
DEBUG = env_bool("GBMS_DEBUG", not PRODUCTION)

SECRET_KEY = os.environ.get("GBMS_SECRET_KEY", "")
if not SECRET_KEY:
    if PRODUCTION:
        raise ImproperlyConfigured("Set GBMS_SECRET_KEY in production.")
    SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"

ALLOWED_HOSTS = env_list("GBMS_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")
CSRF_TRUSTED_ORIGINS = env_list("GBMS_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "daphne",  # must be first: makes `runserver` ASGI-aware (WebSockets)
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "pyapp.apps.PyappConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "pyapp.core.middleware.UserLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "pyapp.core.middleware.SecurityHeadersMiddleware",
    "pyapp.core.middleware.BillingTickMiddleware",
]

ROOT_URLCONF = "pyproject.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "pyapp.core.context_processors.gbms",
            ],
        },
    },
]

WSGI_APPLICATION = "pyproject.wsgi.application"
ASGI_APPLICATION = "pyproject.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# ---- Realtime (chat + live notifications) ----
REDIS_URL = os.environ.get("GBMS_REDIS_URL", "")
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": [REDIS_URL]},
        }
    }
else:  # fine for one server process / development
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# ---- Auth / security ----
AUTHENTICATION_BACKENDS = ["pyapp.core.auth_backends.EmailOrUsernameBackend"]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "landing"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset links valid for 1 hour

DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

if PRODUCTION:
    SECURE_SSL_REDIRECT = env_bool("GBMS_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

ADMIN_URL = os.environ.get("GBMS_ADMIN_URL", "admin/")

# ---- i18n ----
LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ne", "नेपाली")]
LOCALE_PATHS = [BASE_DIR / "locale"]
LANGUAGE_COOKIE_AGE = 60 * 60 * 24 * 365
LANGUAGE_COOKIE_SAMESITE = "Lax"
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True

# ---- Static / media ----
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
try:
    STATIC_ROOT.mkdir(exist_ok=True)
except OSError:
    pass
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- Email ----
if os.environ.get("GBMS_EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["GBMS_EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("GBMS_EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("GBMS_EMAIL_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("GBMS_EMAIL_PASSWORD", "")
    EMAIL_USE_TLS = True
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("GBMS_FROM_EMAIL", "GBMS <no-reply@gbms.local>")

# ---- Online payments (eSewa ePay v2, Khalti ePayment v2) ----
# sandbox = test servers. In production set GBMS_PAY_MODE=live.
# Landlords normally enter THEIR OWN merchant keys in the app (money goes straight to them).
# The platform-level keys below are optional (sandbox testing / a platform-run merchant account).
PAY_MODE = os.environ.get("GBMS_PAY_MODE", "live" if PRODUCTION else "sandbox")
PAYMENTS = {
    "MODE": PAY_MODE,
    "ESEWA_PRODUCT_CODE": os.environ.get("GBMS_ESEWA_PRODUCT_CODE", "EPAYTEST" if PAY_MODE == "sandbox" else ""),
    "ESEWA_SECRET": os.environ.get("GBMS_ESEWA_SECRET", "8gBm/:&EnhH.1/q" if PAY_MODE == "sandbox" else ""),
    "KHALTI_SECRET": os.environ.get("GBMS_KHALTI_SECRET", ""),
    "MIN_AMOUNT": 10,  # Rs; Khalti's minimum
    "SITE_URL": os.environ.get("GBMS_SITE_URL", "").rstrip("/"),
    # in-app "test gateway" so the whole payment flow can be tried without any merchant keys
    "SIMULATOR": env_bool("GBMS_PAY_SIMULATOR", DEBUG and PAY_MODE == "sandbox"),  # e.g. https://gbms.example.com (recommended in production)
}

# ---- Maps / location search ----
GEO = {
    "ENABLED": env_bool("GBMS_GEO_REMOTE", True),  # False = only the built-in list of localities
    "BASE_URL": os.environ.get("GBMS_GEOCODER_URL", "https://nominatim.openstreetmap.org").rstrip("/"),
    "COUNTRY": os.environ.get("GBMS_GEO_COUNTRY", "np"),
    "USER_AGENT": "GBMS-Gharbhanda/1.0 (" + os.environ.get("GBMS_GEO_CONTACT", "admin@gbms.local") + ")",
    "TIMEOUT": 6,
}

# ---- GBMS business settings ----
GBMS = {
    "CURRENCY": "Rs.",
    # monthly rent bands used for the "Budget / Standard / Premium" categories
    "PRICE_BUDGET_MAX": 6000,
    "PRICE_STANDARD_MAX": 12000,
    "MAX_ROOM_IMAGES": 10,
    "MAX_UPLOAD_MB": 5,
    "LOGIN_MAX_ATTEMPTS": 5,
    "LOGIN_LOCK_SECONDS": 600,
    "BILL_REMINDER_DAYS_BEFORE": 3,
    "BILLING_TICK_SECONDS": 3600,  # how often the lazy billing cycle may run
    "EMAIL_NOTIFICATIONS": True,
}

import sys  # noqa: E402

if "test" in sys.argv:  # fast hashing for the test-suite only
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
