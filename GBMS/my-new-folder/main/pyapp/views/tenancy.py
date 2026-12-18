
from django.utils.translation import gettext
from pyapp.core.i18n import T
from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from pyapp.forms import AddTenancyForm, ChargeForm, JoinRoomForm, MonthForm, TenancyForm
from pyapp.models import Application, Complaint, Conversation, Room, Tenancy, TenancyCharge, TenancyRequest
from pyapp.services.notifications import notify
from pyapp.core.permissions import landlord_required, renter_required, tenancy_required


@landlord_required
def tenants_list(request):
    qs = Tenancy.objects.filter(room__landlord=request.user).select_related("room", "tenant", "tenant__profile")
    reqs = TenancyRequest.objects.filter(room__landlord=request.user, status="pending").select_related("room", "user", "user__profile")
    return render(request, "tenancy/list.html", {
        "active": qs.filter(is_active=True), "past": qs.filter(is_active=False), "requests": reqs,
    })


@landlord_required
def tenant_add(request):
    initial = {}
    room_id, email = request.GET.get("room"), request.GET.get("email")
    if room_id and room_id.isdigit():
        room = Room.objects.filter(pk=room_id, landlord=request.user).first()
        if room:
            initial.update(room=room.pk, monthly_rent=room.price, security_deposit=room.deposit)
    if email:
        initial["tenant_email"] = email
    form = AddTenancyForm(request.user, request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                t = form.save(commit=False)
                t.room, t.tenant = form.cleaned_data["room"], form.tenant
                t.save()
                t.room.status = Room.FIXED
                t.room.save(update_fields=["status", "updated_at"])
                Application.objects.filter(room=t.room, seeker=t.tenant).update(status=Application.ACCEPTED)
                TenancyRequest.objects.filter(room=t.room, user=t.tenant, status="pending").update(status="approved")
                Conversation.objects.get_or_create(room=t.room, renter=t.tenant, defaults={"landlord": request.user})
        except IntegrityError:
            messages.error(request, gettext("That room already has an active tenant."))
        else:
            notify(t.tenant, "tenancy", T("You're now linked to %(title)s", title=t.room.title),
                   T("Monthly rent %(monthly_rent)s. Bills, complaints and chat are ready in GBMS.", monthly_rent=f"{t.monthly_rent:,}"), reverse("tenant_room"))
            messages.success(request, gettext("Tenant added. Room marked Fixed. Bills will be generated automatically each month."))
            return redirect("tenant_detail", pk=t.pk)
    return render(request, "tenancy/form.html", {"form": form, "adding": True})


@landlord_required
def tenant_detail(request, pk):
    t = get_object_or_404(Tenancy.objects.select_related("room", "tenant", "tenant__profile"), pk=pk, room__landlord=request.user)
    today = timezone.localdate()
    return render(request, "tenancy/detail.html", {
        "t": t, "bills": t.bills.all()[:12], "charges": t.charges.all(), "charge_form": ChargeForm(),
        "complaints": Complaint.objects.filter(tenancy=t)[:5], "this_month": today.strftime("%Y-%m"),
        "conversation": Conversation.objects.filter(room=t.room, renter=t.tenant).first(),
    })


@landlord_required
def tenant_edit(request, pk):
    t = get_object_or_404(Tenancy, pk=pk, room__landlord=request.user)
    form = TenancyForm(request.POST or None, instance=t)
    if request.method == "POST" and form.is_valid():
        form.save()
        notify(t.tenant, "tenancy", T("Rent terms updated"), T("Your landlord updated your rent details."), reverse("tenant_room"), email=False)
        messages.success(request, gettext("Pricing updated. Future bills will use the new amounts."))
        return redirect("tenant_detail", pk=t.pk)
    return render(request, "tenancy/form.html", {"form": form, "adding": False, "t": t})


@landlord_required
@require_POST
def tenant_end(request, pk):
    t = get_object_or_404(Tenancy, pk=pk, room__landlord=request.user, is_active=True)
    with transaction.atomic():
        t.is_active, t.end_date = False, timezone.localdate()
        t.save(update_fields=["is_active", "end_date"])
        t.room.status = Room.AVAILABLE
        t.room.save(update_fields=["status", "updated_at"])
    notify(t.tenant, "tenancy", T("Tenancy ended"), T("Your tenancy at %(title)s was closed by the landlord.", title=t.room.title), "/dashboard/")
    messages.success(request, gettext("Tenancy ended. The room is Available again."))
    return redirect("tenants_list")


@landlord_required
@require_POST
def charge_add(request, pk):
    t = get_object_or_404(Tenancy, pk=pk, room__landlord=request.user)
    form = ChargeForm(request.POST)
    if form.is_valid():
        c = form.save(commit=False)
        c.tenancy = t
        c.save()
        messages.success(request, gettext("Added “%(name)s” to monthly charges.") % {"name": c.name})
    else:
        messages.error(request, gettext("Enter a charge name and a positive amount."))
    return redirect("tenant_detail", pk=pk)


@landlord_required
@require_POST
def charge_delete(request, pk, charge_pk):
    c = get_object_or_404(TenancyCharge, pk=charge_pk, tenancy__pk=pk, tenancy__room__landlord=request.user)
    c.delete()
    messages.success(request, gettext("Charge removed."))
    return redirect("tenant_detail", pk=pk)


@tenancy_required
def tenant_room(request):
    t = request.tenancy
    return render(request, "tenancy/my_room.html", {
        "t": t, "room": t.room, "landlord": t.room.landlord, "charges": t.charges.filter(is_active=True),
        "conversation": Conversation.objects.filter(room=t.room, renter=request.user).first(),
        "map_rooms": [{
            "id": t.room.pk, "title": t.room.title, "price": t.room.price, "lat": t.room.latitude, "lng": t.room.longitude,
            "status": t.room.status, "statusLabel": t.room.get_status_display(), "address": t.room.address,
            "url": t.room.get_absolute_url(), "img": "",
        }] if t.room.has_location else [],
    })


@renter_required
def join_room(request):
    from pyapp.core.permissions import active_tenancy
    if active_tenancy(request.user):
        return redirect("tenant_room")
    form = JoinRoomForm(request.POST or None, initial={"code": request.GET.get("code", "")})
    pending = TenancyRequest.objects.filter(user=request.user, status="pending").select_related("room")
    if request.method == "POST" and form.is_valid():
        room = Room.objects.filter(code=form.cleaned_data["code"]).select_related("landlord").first()
        if room is None:
            form.add_error("code", gettext("No room with this code. Ask your landlord for the correct code."))
        elif room.tenancies.filter(is_active=True).exists():
            form.add_error("code", gettext("This room already has a tenant linked. Contact your landlord."))
        elif TenancyRequest.objects.filter(room=room, user=request.user, status="pending").exists():
            form.add_error("code", gettext("You already sent a request for this room."))
        else:
            TenancyRequest.objects.create(room=room, user=request.user, message=form.cleaned_data["message"])
            notify(room.landlord, "tenancy", T("Tenant wants to link to your room"),
                   T("%(v0)s says they live in %(title)s.", v0=request.user.get_full_name() or request.user.username, title=room.title), "/manage/applications/")
            messages.success(request, gettext("Request sent. You'll be notified when your landlord approves."))
            return redirect("join_room")
    return render(request, "tenancy/join.html", {"form": form, "pending": pending})


@landlord_required
@require_POST
def join_request_action(request, pk, action):
    r = get_object_or_404(TenancyRequest, pk=pk, room__landlord=request.user, status="pending")
    if action == "approve":
        return redirect(f"{reverse('tenant_add')}?room={r.room_id}&email={r.user.email}")
    if action == "reject":
        r.status = "rejected"
        r.save(update_fields=["status"])
        notify(r.user, "tenancy", T("Link request declined"), T("Your request for %(title)s was declined.", title=r.room.title), "/dashboard/")
        messages.info(request, gettext("Request rejected."))
    return redirect("landlord_applications")


@landlord_required
@require_POST
def generate_bill(request, pk):
    from pyapp.services.billing import announce_bill, build_bill
    t = get_object_or_404(Tenancy, pk=pk, room__landlord=request.user, is_active=True)
    form = MonthForm(request.POST)
    if not form.is_valid():
        messages.error(request, gettext("Choose a valid month."))
        return redirect("tenant_detail", pk=pk)
    y, m = form.cleaned_data["month"]
    bill, created = build_bill(t, y, m)
    if created:
        announce_bill(bill)
        messages.success(request, gettext("Bill generated and the tenant was notified."))
    else:
        messages.info(request, gettext("A bill for that month already exists."))
    return redirect("bill_detail", pk=bill.pk)
