from django.utils.translation import gettext
from pyapp.core.i18n import T
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from pyapp.services import billing as engine
from pyapp.forms import ClaimForm, ItemForm, MeterForm, PaymentForm
from pyapp.models import Bill, BillItem, PaymentSettings, Tenancy
from pyapp.services import gateways as gw
from pyapp.services.notifications import notify
from pyapp.core.permissions import is_landlord, landlord_required, renter_required


def _bill_for(user, pk, landlord_only=False, tenant_only=False):
    bill = get_object_or_404(Bill.objects.select_related("tenancy", "tenancy__room", "tenancy__tenant", "tenancy__room__landlord"), pk=pk)
    t = bill.tenancy
    as_landlord = t.room.landlord_id == user.pk
    as_tenant = t.tenant_id == user.pk
    if landlord_only and not as_landlord or tenant_only and not as_tenant or not (as_landlord or as_tenant):
        raise PermissionDenied
    return bill, as_landlord


@login_required
def bills_list(request):
    u = request.user
    landlord = is_landlord(u)
    qs = Bill.objects.select_related("tenancy", "tenancy__room", "tenancy__tenant")
    qs = qs.filter(tenancy__room__landlord=u) if landlord else qs.filter(tenancy__tenant=u)
    status = request.GET.get("status", "")
    if status == "overdue":
        qs = qs.exclude(status=Bill.PAID).filter(due_date__lt=timezone.localdate())
    elif status in dict(Bill.STATUS_CHOICES):
        qs = qs.filter(status=status)
    tenancy = request.GET.get("tenancy", "")
    if landlord and tenancy.isdigit():
        qs = qs.filter(tenancy_id=int(tenancy))
    return render(request, "billing/list.html", {
        "bills": qs[:100], "is_landlord_view": landlord, "status": status,
        "tenancies": Tenancy.objects.filter(room__landlord=u, is_active=True).select_related("tenant") if landlord else [],
        "active_tenancy_id": tenancy,
    })


@login_required
def bill_detail(request, pk):
    bill, as_landlord = _bill_for(request.user, pk)
    landlord = bill.tenancy.room.landlord
    return render(request, "billing/detail.html", {
        "gateways": [] if as_landlord or bill.status == Bill.PAID else gw.available_gateways(landlord),
        "pay_settings": PaymentSettings.objects.filter(landlord=landlord).first(),
        "online_ops": bill.online_payments.select_related("payer")[:6],
        "min_online": settings.PAYMENTS["MIN_AMOUNT"],
        "bill": bill, "t": bill.tenancy, "as_landlord": as_landlord, "items": bill.items.all(), "payments": bill.payments.all(),
        "meter_form": MeterForm(initial={"curr_reading": bill.curr_reading}),
        "item_form": ItemForm(), "claim_form": ClaimForm(),
        "payment_form": PaymentForm(initial={"amount": bill.balance, "paid_on": date.today()}),
    })


@landlord_required
@require_POST
def bill_reading(request, pk):
    bill, _ = _bill_for(request.user, pk, landlord_only=True)
    form = MeterForm(request.POST)
    prev = bill.prev_reading if bill.prev_reading is not None else bill.tenancy.last_meter_reading
    if form.is_valid() and form.cleaned_data["curr_reading"] >= prev:
        engine.set_meter_reading(bill, form.cleaned_data["curr_reading"])
        messages.success(request, gettext("Electricity calculated and tenant notified."))
    else:
        messages.error(request, gettext("Enter a reading of %(prev)s or more (previous reading was %(prev2)s).") % {"prev": prev, "prev2": prev})
    return redirect("bill_detail", pk=pk)


@landlord_required
@require_POST
def bill_item_add(request, pk):
    bill, _ = _bill_for(request.user, pk, landlord_only=True)
    form = ItemForm(request.POST)
    if form.is_valid():
        BillItem.objects.create(bill=bill, label=form.cleaned_data["label"], amount=form.cleaned_data["amount"], kind="other")
        bill.recalc()
        notify(bill.tenancy.tenant, "bill", T("Bill updated"), T("“%(v0)s” was added to your bill.", v0=form.cleaned_data['label']),
               reverse("bill_detail", args=[bill.pk]), email=False)
        messages.success(request, gettext("Item added."))
    else:
        messages.error(request, gettext("Enter a label and a positive amount."))
    return redirect("bill_detail", pk=pk)


@landlord_required
@require_POST
def bill_item_delete(request, pk, item_pk):
    bill, _ = _bill_for(request.user, pk, landlord_only=True)
    get_object_or_404(BillItem, pk=item_pk, bill=bill).delete()
    bill.recalc()
    messages.success(request, gettext("Item removed."))
    return redirect("bill_detail", pk=pk)


@landlord_required
@require_POST
def bill_payment(request, pk):
    bill, _ = _bill_for(request.user, pk, landlord_only=True)
    form = PaymentForm(request.POST)
    if form.is_valid() and form.cleaned_data["amount"] <= bill.balance:
        engine.record_payment(bill, form.cleaned_data["amount"], form.cleaned_data["method"],
                              form.cleaned_data["paid_on"], form.cleaned_data["note"], request.user)
        messages.success(request, gettext("Payment recorded."))
    else:
        messages.error(request, gettext("Enter a valid amount up to the balance (%(balance)s).") % {"balance": f"{bill.balance:,}"})
    return redirect("bill_detail", pk=pk)


@renter_required
@require_POST
def bill_claim(request, pk):
    bill, _ = _bill_for(request.user, pk, tenant_only=True)
    if bill.status == Bill.PAID:
        return redirect("bill_detail", pk=pk)
    form = ClaimForm(request.POST)
    note = form.cleaned_data["note"] if form.is_valid() else ""
    bill.payment_claimed, bill.claim_note = True, note
    bill.save(update_fields=["payment_claimed", "claim_note"])
    t = bill.tenancy
    notify(t.room.landlord, "bill", T("%(v0)s says they paid", v0=t.tenant.get_full_name() or t.tenant.username),
           f"{bill.month:%B %Y} bill. {note}".strip(), reverse("bill_detail", args=[bill.pk]))
    messages.success(request, gettext("Landlord notified. They will confirm your payment."))
    return redirect("bill_detail", pk=pk)
