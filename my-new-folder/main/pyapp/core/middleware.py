import logging

from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://tile.openstreetmap.org",
    "font-src 'self' data:",
    "connect-src 'self' ws: wss: https://nominatim.openstreetmap.org",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self' https://*.esewa.com.np https://*.khalti.com",
])


class SecurityHeadersMiddleware:
    """CSP, permissions policy and no-store for logged-in pages."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path
        if not path.startswith("/" + settings.ADMIN_URL):
            response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), microphone=()")
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and "text/html" in response.get("Content-Type", ""):
            response.headers["Cache-Control"] = "private, no-store"
        return response


class BillingTickMiddleware:
    """Runs the billing cycle at most once per BILLING_TICK_SECONDS, no cron needed.

    (For guaranteed delivery also schedule `python manage.py run_billing` daily.)
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(("/static/", "/media/", "/ws/")):
            if cache.add("gbms:billing_tick", 1, settings.GBMS["BILLING_TICK_SECONDS"]):
                try:
                    from pyapp.services.billing import run_billing_cycle

                    run_billing_cycle()
                except Exception:
                    log.exception("billing cycle failed")
        return self.get_response(request)


class UserLanguageMiddleware:
    """Signed-in users get the language saved on their profile (until they pick one on this device)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils import translation

        cookie, remember = settings.LANGUAGE_COOKIE_NAME, None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and cookie not in request.COOKIES:
            from pyapp.core.i18n import user_language

            lang = user_language(user)
            if lang != translation.get_language():
                translation.activate(lang)
                request.LANGUAGE_CODE = lang
            remember = lang
        response = self.get_response(request)
        if remember:
            response.set_cookie(cookie, remember, max_age=settings.LANGUAGE_COOKIE_AGE, samesite=settings.LANGUAGE_COOKIE_SAMESITE)
        return response
