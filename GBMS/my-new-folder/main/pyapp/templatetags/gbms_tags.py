from django import template
from django.conf import settings
from django.utils.translation import gettext

register = template.Library()


@register.filter
def money(value):
    try:
        return f"{gettext(settings.GBMS['CURRENCY'])} {int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "-"


@register.filter
def pct(value, total):
    try:
        return int(100 * float(value) / float(total)) if float(total) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def initials(user):
    name = (user.get_full_name() or user.username or "?").split()
    return "".join(p[0] for p in name[:2]).upper()


@register.filter
def avatar(user):
    try:
        return user.profile.photo.url if user.profile.photo else ""
    except Exception:
        return ""


@register.filter
def name(user):
    return user.get_full_name() or user.username


@register.filter
def phone(user):
    try:
        return user.profile.phone
    except Exception:
        return ""
