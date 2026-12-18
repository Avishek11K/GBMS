from django.conf import settings
from django.utils.translation import gettext, gettext_noop
from django.urls import reverse

from pyapp.models import Application, Complaint, Message, Notification, Profile, TenancyRequest, QUICK_PROBLEMS
from pyapp.core.permissions import active_tenancy, get_profile


# Strings used by the JavaScript files (see static/js). Key = English text.
JS_STRINGS = [
    gettext_noop("Copied: "), gettext_noop("Saved to your list"), gettext_noop("Removed from saved"), gettext_noop("Please wait..."),
    gettext_noop("Dismiss"), gettext_noop("Searching…"), gettext_noop("No match. Try a nearby landmark, or tap the map."),
    gettext_noop("Online search is unavailable right now. Tap the map instead."), gettext_noop("Search failed. Check your connection or tap the map."),
    gettext_noop("Could not get your location. Search for it or tap the map."), gettext_noop("Pin set near "),
    gettext_noop("Pin set. Drag the pin to fine-tune."), gettext_noop("Rs."), gettext_noop("/ month"), gettext_noop("km away"),
    gettext_noop("Could not get your location. Allow location access or search for an area."), gettext_noop("Live"),
    gettext_noop("Reconnecting..."), gettext_noop("No access"), gettext_noop("Reconnecting, please try again in a moment."),
    gettext_noop("Message from "), gettext_noop("typing..."), gettext_noop("This room is now fixed with another tenant. Messaging is closed."),
    gettext_noop("Too many searches. Please wait a moment."),
]


def js_strings():
    return {s: gettext(s) for s in JS_STRINGS}


def gbms(request):
    ctx = {"CURRENCY": gettext(settings.GBMS["CURRENCY"]), "js_strings": js_strings(), "QUICK_PROBLEMS": QUICK_PROBLEMS}
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return ctx
    profile = get_profile(user)
    ctx.update(profile=profile, is_landlord=profile.role == Profile.LANDLORD, email_unverified=not profile.email_verified)
    ctx["notif_unread"] = Notification.objects.filter(user=user, is_read=False).count()
    ctx["chat_unread"] = (
        Message.objects.filter(read_at__isnull=True)
        .exclude(sender=user)
        .filter(conversation__renter=user)
        .count()
        + Message.objects.filter(read_at__isnull=True)
        .exclude(sender=user)
        .filter(conversation__landlord=user)
        .count()
    )
    if ctx["is_landlord"]:
        ctx["pending_applications"] = Application.objects.filter(
            room__landlord=user, status=Application.PENDING
        ).count()
        ctx["pending_requests"] = TenancyRequest.objects.filter(room__landlord=user, status="pending").count()
        ctx["open_complaints"] = Complaint.objects.filter(
            tenancy__room__landlord=user, status__in=[Complaint.OPEN, Complaint.IN_PROGRESS]
        ).count()
    else:
        tenancy = active_tenancy(user)
        ctx["my_tenancy"] = tenancy
        ctx["has_tenancy"] = tenancy is not None
    url_name = getattr(getattr(request, "resolver_match", None), "url_name", "") or ""
    ctx["url_name"] = url_name
    ctx["nav"] = _nav(ctx, url_name, request.GET.get("view") == "map")
    return ctx


def _item(name, icon, label, names, badge=0, primary=False, query="", group=""):
    return {"href": reverse(name) + query, "icon": icon, "label": label, "badge": badge, "group": group,
            "primary": primary, "names": set(names), "key": name + query}


def _nav(ctx, current, map_view):
    if ctx["is_landlord"]:
        items = [
            _item("dashboard", "bi-grid-1x2", gettext("Dashboard"), ["dashboard"], primary=True, group=gettext("Overview")),
            _item("my_rooms", "bi-houses", gettext("My rooms"), ["my_rooms", "room_create", "room_edit", "room_delete"], primary=True, group=gettext("Properties")),
            _item("tenants_list", "bi-people", gettext("Tenants"), ["tenants_list", "tenant_add", "tenant_detail", "tenant_edit"], primary=True, group=gettext("Properties")),
            _item("landlord_applications", "bi-inbox", gettext("Requests"), ["landlord_applications"], ctx["pending_applications"] + ctx["pending_requests"], group=gettext("Properties")),
            _item("bills", "bi-receipt", gettext("Bills"), ["bills", "bill_detail"], group=gettext("Money")),
            _item("payments", "bi-credit-card", gettext("Payments"), ["payments", "payment_settings", "receipt"], group=gettext("Money")),
            _item("complaints", "bi-tools", gettext("Complaints"), ["complaints", "complaint_detail"], ctx["open_complaints"], group=gettext("Support")),
            _item("inbox", "bi-chat-dots", gettext("Messages"), ["inbox", "chat_thread"], ctx["chat_unread"], primary=True, group=gettext("Support")),
            _item("room_list", "bi-map", gettext("Browse map"), ["room_list"], query="?view=map", group=gettext("Explore")),
        ]
    else:
        items = [
            _item("dashboard", "bi-grid-1x2", gettext("Dashboard"), ["dashboard"], primary=True, group=gettext("Overview")),
            _item("room_list", "bi-search", gettext("Find rooms"), ["room_list", "room_detail"], primary=True, group=gettext("Find a home")),
            _item("room_list", "bi-geo-alt", gettext("Map"), ["room_list"], query="?view=map", group=gettext("Find a home")),
            _item("saved_rooms", "bi-heart", gettext("Saved"), ["saved_rooms"], group=gettext("Find a home")),
            _item("my_applications", "bi-file-earmark-person", gettext("Applications"), ["my_applications"], group=gettext("Find a home")),
            _item("inbox", "bi-chat-dots", gettext("Messages"), ["inbox", "chat_thread"], ctx["chat_unread"], primary=True, group=gettext("Support")),
        ]
        if ctx.get("has_tenancy"):
            items[1]["primary"] = False
            items[2:2] = []
            items.insert(1, _item("tenant_room", "bi-house-door", gettext("My room"), ["tenant_room"], primary=True, group=gettext("My home")))
            items.insert(2, _item("bills", "bi-receipt", gettext("Bills"), ["bills", "bill_detail"], primary=True, group=gettext("My home")))
            items.insert(3, _item("payments", "bi-credit-card", gettext("Payments"), ["payments", "receipt"], group=gettext("My home")))
            items.insert(4, _item("complaints", "bi-tools", gettext("Complaints"), ["complaints", "complaint_detail"], group=gettext("My home")))
        else:
            items.insert(1, _item("join_room", "bi-key", gettext("Link my room"), ["join_room"], group=gettext("Find a home")))
    for it in items:
        on_map = it["key"].endswith("view=map")
        it["active"] = current in it["names"] and (on_map == map_view if it["key"].startswith("room_list") else True)
    return items
