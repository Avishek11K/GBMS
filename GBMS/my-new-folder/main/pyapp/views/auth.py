from django.utils.translation import gettext
import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.mail import send_mail
from django.urls import reverse
from django.core.cache import cache
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from pyapp.forms import LoginForm, RegisterForm
from pyapp.models import Room, Tenancy
from pyapp.core.permissions import get_profile


def _ip(request):
    return request.META.get("REMOTE_ADDR", "?")


def _keys(request, ident):
    h = hashlib.sha256(f"{_ip(request)}|{ident.lower()}".encode()).hexdigest()[:24]
    return f"login:acct:{h}", f"login:ip:{hashlib.sha256(_ip(request).encode()).hexdigest()[:16]}"


def _safe_next(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return ""


def landing(request):
    rooms = (Room.objects.exclude(status=Room.FIXED).select_related("landlord").prefetch_related("images")[:6])
    stats = {
        "rooms": Room.objects.count(),
        "tenants": Tenancy.objects.filter(is_active=True).count(),
    }
    return render(request, "landing.html", {"rooms": rooms, "stats": stats})


def _send_verification(request, user):
    token = signing.dumps({"u": user.pk, "e": user.email}, salt="verify-email")
    link = request.build_absolute_uri(reverse("verify_email", args=[token]))
    body = gettext("Namaste %(name)s,\n\nConfirm your email to secure your account:\n%(link)s\n\nThe link works for 3 days.") % {"name": user.first_name, "link": link}
    send_mail(gettext("Verify your GBMS email"), body, None, [user.email], fail_silently=True)


def verify_email(request, token):
    try:
        data = signing.loads(token, salt="verify-email", max_age=3 * 24 * 3600)
        profile = get_profile_by_id(data["u"], data["e"])
    except (signing.BadSignature, KeyError, LookupError):
        messages.error(request, gettext("This verification link is invalid or has expired. Log in and request a new one."))
        return redirect("login")
    profile.email_verified = True
    profile.save(update_fields=["email_verified"])
    messages.success(request, gettext("Email verified. Thank you!"))
    return redirect("dashboard" if request.user.is_authenticated else "login")


def get_profile_by_id(user_id, email):
    from pyapp.models import Profile

    profile = Profile.objects.select_related("user").get(user_id=user_id)
    if profile.user.email != email:
        raise LookupError
    return profile


@login_required
@require_POST
def resend_verification(request):
    if get_profile(request.user).email_verified:
        return redirect("dashboard")
    key = f"verify-mail:{request.user.pk}"
    if not cache.add(key, 1, 60):
        messages.warning(request, gettext("A link was just sent. Please wait a minute before requesting another."))
    else:
        _send_verification(request, request.user)
        messages.success(request, gettext("Verification link sent to %(email)s.") % {"email": request.user.email})
    back = request.POST.get("back", "")
    return redirect(back if back.startswith("/") and not back.startswith("//") else "dashboard")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    initial = {"role": request.GET.get("role")} if request.GET.get("role") in ("landlord", "roomseeker", "tenant") else None
    form = RegisterForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        _send_verification(request, user)
        login(request, user, backend="pyapp.core.auth_backends.EmailOrUsernameBackend")
        messages.success(request, gettext("Welcome to GBMS, %(first_name)s! Let's set up your profile.") % {"first_name": user.first_name})
        return redirect("profile")
    return render(request, "auth/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    cfg = settings.GBMS
    form = LoginForm(request.POST or None)
    locked = False
    if request.method == "POST" and form.is_valid():
        ident = form.cleaned_data["identifier"]
        acct_key, ip_key = _keys(request, ident)
        if cache.get(acct_key, 0) >= cfg["LOGIN_MAX_ATTEMPTS"] or cache.get(ip_key, 0) >= cfg["LOGIN_MAX_ATTEMPTS"] * 4:
            locked = True
        else:
            user = authenticate(request, username=ident, password=form.cleaned_data["password"])
            if user is not None:
                cache.delete(acct_key)
                login(request, user)
                get_profile(user)
                return redirect(_safe_next(request) or "dashboard")
            for k in (acct_key, ip_key):
                try:
                    cache.incr(k)
                except ValueError:
                    cache.set(k, 1, cfg["LOGIN_LOCK_SECONDS"])
            form.add_error(None, gettext("Incorrect email or password."))
    return render(request, "auth/login.html", {
        "form": form, "locked": locked, "next": _safe_next(request),
        "lock_minutes": settings.GBMS["LOGIN_LOCK_SECONDS"] // 60,
    })


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, gettext("You have been logged out."))
    return redirect("landing")
