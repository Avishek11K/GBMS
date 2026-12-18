from django.contrib.auth.decorators import login_required
from django.urls import reverse
from django.utils.formats import date_format
from django.utils.translation import gettext
from pyapp.services import geo
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone

from pyapp.models import (
    Application, Bill, Complaint, Conversation, Favorite, Room, Tenancy, TenancyRequest,
)
from pyapp.core.permissions import active_tenancy, get_profile


@login_required
def dashboard(request):
    profile = get_profile(request.user)
    if profile.is_landlord:
        return _landlord(request)
    tenancy = active_tenancy(request.user)
    if tenancy:
        return _tenant(request, tenancy)
    return _seeker(request, profile)


def _landlord(request):
    u = request.user
    today = timezone.localdate()
    rooms = Room.objects.filter(landlord=u)
    by_status = {s: rooms.filter(status=s).count() for s, _ in Room.STATUS_CHOICES}
    total_rooms = rooms.count()
    tenancies = Tenancy.objects.filter(room__landlord=u, is_active=True).select_related("room", "tenant")
    month_bills = Bill.objects.filter(tenancy__room__landlord=u, month=today.replace(day=1))
    expected = month_bills.aggregate(s=Sum("total"))["s"] or 0
    collected = month_bills.aggregate(s=Sum("paid_amount"))["s"] or 0
    overdue = (Bill.objects.filter(tenancy__room__landlord=u, due_date__lt=today).exclude(status=Bill.PAID)
               .select_related("tenancy__tenant", "tenancy__room")[:5])
    todo = _landlord_todo(u, today)
    ctx = {
        "todo": todo[:6], "todo_more": max(len(todo) - 6, 0),
        "status_bar": [(label, key, by_status[key], int(100 * by_status[key] / total_rooms) if total_rooms else 0)
                       for key, label in Room.STATUS_CHOICES],
        "total_rooms": total_rooms, "by_status": by_status,
        "occupied": tenancies.count(),
        "occupancy": int(100 * tenancies.count() / total_rooms) if total_rooms else 0,
        "expected": expected, "collected": collected, "pending_amount": max(expected - collected, 0),
        "collect_pct": int(100 * collected / expected) if expected else 0,
        "overdue": overdue,
        "needs_reading": Bill.objects.filter(tenancy__room__landlord=u, needs_reading=True).select_related("tenancy__tenant", "tenancy__room")[:5],
        "applications": Application.objects.filter(room__landlord=u, status=Application.PENDING).select_related("room", "seeker")[:5],
        "join_requests": TenancyRequest.objects.filter(room__landlord=u, status="pending").select_related("room", "user")[:5],
        "complaints": Complaint.objects.filter(tenancy__room__landlord=u, status__in=["open", "in_progress"]).select_related("tenancy__room", "tenancy__tenant")[:5],
        "conversations": Conversation.objects.filter(landlord=u).select_related("room", "renter")[:4],
        "recent_rooms": rooms.prefetch_related("images")[:4],
        "no_rooms": total_rooms == 0,
    }
    return render(request, "dashboard/landlord.html", ctx)


def _landlord_todo(u, today):
    """One prioritised list of everything that needs the landlord's attention."""
    items = []
    for c in Complaint.objects.filter(tenancy__room__landlord=u, status__in=["open", "in_progress"]).select_related("tenancy__room", "tenancy__tenant"):
        items.append({"p": 0 if c.urgent else 4, "icon": c.icon, "tone": "orange", "badge": "urgent" if c.urgent else "",
                      "title": c.title, "sub": f"{c.tenancy.tenant.get_full_name() or c.tenancy.tenant.username} · {c.tenancy.room.title}",
                      "href": reverse("complaint_detail", args=[c.pk])})
    for b in Bill.objects.filter(tenancy__room__landlord=u, due_date__lt=today).exclude(status=Bill.PAID).select_related("tenancy__tenant", "tenancy__room"):
        name = b.tenancy.tenant.get_full_name() or b.tenancy.tenant.username
        items.append({"p": 1, "icon": "bi-clock-history", "tone": "red", "badge": "overdue",
                      "title": f"{name} · {date_format(b.month, 'F')}",
                      "sub": gettext("%(amount)s unpaid · %(room)s") % {"amount": f"{gettext('Rs.')} {b.balance:,}", "room": b.tenancy.room.title},
                      "href": reverse("bill_detail", args=[b.pk])})
    for a in Application.objects.filter(room__landlord=u, status=Application.PENDING).select_related("room", "seeker"):
        items.append({"p": 2, "icon": "bi-file-earmark-person", "tone": "violet", "badge": "",
                      "title": gettext("New application: %(name)s") % {"name": a.seeker.get_full_name() or a.seeker.username},
                      "sub": a.room.title, "href": reverse("landlord_applications")})
    for r in TenancyRequest.objects.filter(room__landlord=u, status="pending").select_related("room", "user"):
        items.append({"p": 3, "icon": "bi-key", "tone": "teal", "badge": "",
                      "title": gettext("%(name)s wants to link") % {"name": r.user.get_full_name() or r.user.username},
                      "sub": r.room.title, "href": reverse("landlord_applications")})
    for b in Bill.objects.filter(tenancy__room__landlord=u, needs_reading=True).select_related("tenancy__tenant", "tenancy__room"):
        items.append({"p": 5, "icon": "bi-speedometer2", "tone": "blue", "badge": "",
                      "title": gettext("Enter meter reading · %(name)s") % {"name": b.tenancy.tenant.get_full_name() or b.tenancy.tenant.username},
                      "sub": f"{date_format(b.month, 'F Y')} · {b.tenancy.room.title}", "href": reverse("bill_detail", args=[b.pk])})
    return sorted(items, key=lambda i: i["p"])


def _tenant(request, tenancy):
    u = request.user
    bills = tenancy.bills.all()
    current = bills.exclude(status=Bill.PAID).order_by("due_date").first()
    conv = Conversation.objects.filter(room=tenancy.room, renter=u).first()
    ctx = {
        "tenancy": tenancy, "room": tenancy.room, "landlord": tenancy.room.landlord,
        "current_bill": current, "recent_bills": bills[:4],
        "paid_total": sum(b.paid_amount for b in bills),
        "complaints": Complaint.objects.filter(tenancy=tenancy)[:4],
        "open_count": Complaint.objects.filter(tenancy=tenancy, status__in=["open", "in_progress"]).count(),
        "conversation": conv,
    }
    return render(request, "dashboard/tenant.html", ctx)


def _seeker(request, profile):
    u = request.user
    apps = Application.objects.filter(seeker=u)
    ctx = {
        "is_tenant_role": profile.role == "tenant",
        "app_counts": {s: apps.filter(status=s).count() for s in ("pending", "accepted", "declined")},
        "applications": apps.select_related("room")[:4],
        "saved_count": Favorite.objects.filter(user=u).count(),
        "conversations": Conversation.objects.filter(renter=u).select_related("room", "landlord")[:4],
        "latest": Room.objects.exclude(status=Room.FIXED).prefetch_related("images")[:6],
        "areas": [{"name": p["name"], "href": f"{reverse('room_list')}?lat={p['lat']}&lng={p['lng']}&near={p['name']}"} for p in geo.popular_places()],
        "join_pending": TenancyRequest.objects.filter(user=u, status="pending").select_related("room")[:3],
    }
    return render(request, "dashboard/seeker.html", ctx)
