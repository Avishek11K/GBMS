import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.mail import send_mail
from django.utils import translation

from pyapp.models import Notification

log = logging.getLogger(__name__)


def push(user_id, payload):
    """Send a live event to every open browser tab of this user."""
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(f"user_{user_id}", {"type": "user.event", "payload": payload})
    except Exception:  # realtime is best-effort; the DB notification is the source of truth
        log.exception("push failed")


def notify(user, kind, title, body="", url="", email=True, key=""):
    """Create a notification. `title`/`body` may be T(...) (translated in the RECIPIENT's language) or plain text."""
    from pyapp.core.i18n import text_for, user_language

    title, body = text_for(user, title), text_for(user, body)
    n = Notification.objects.create(user=user, kind=kind, title=title[:140], body=body[:300], url=url, key=key)
    push(user.pk, {
        "type": "notify", "id": n.pk, "title": n.title, "body": n.body,
        "url": f"/notifications/{n.pk}/go/", "icon": n.icon,
    })
    if email and user.email and settings.GBMS.get("EMAIL_NOTIFICATIONS"):
        try:
            with translation.override(user_language(user)):
                footer = translation.gettext("Open GBMS to view details.")
            send_mail(f"[GBMS] {n.title}", f"{n.body}\n\n{footer}", None, [user.email], fail_silently=True)
        except Exception:
            log.exception("email failed")
    return n
