from django.utils.translation import gettext
import csv
import logging
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from pyapp.services import gateways as gw
from pyapp.services import payments as engine
from pyapp.forms import PaymentSettingsForm
from pyapp.models import Bill, OnlinePayment, Payment, PaymentSettings
from pyapp.core.permissions import is_landlord, landlord_required, renter_required

log = logging.getLogger(__name__)


def site_url(request):
    return settings.PAYMENTS["SITE_URL"] or f"{request.scheme}://{request.get_host()}"


def _back_to_bill(op):
    return redirect("bill_detail", pk=op.bill_id)


def _report(request, op, status):
    if status == OnlinePayment.SUCCESS:
        messages.success(request, gettext("Payment successful! Your landlord has been notified and your receipt is ready."))
    elif status == OnlinePayment.PENDING:
        messages.info(request, gettext("Your payment is being verified. This page updates once the gateway confirms it."))
    elif status == OnlinePayment.CANCELED:
        messages.warning(request, gettext("Payment cancelled. You were not charged."))
    else:
        messages.error(request, gettext("The payment did not go through. If money was deducted it will be confirmed automatically, or contact your landlord."))


# ---------------------------------------------------------------- start
@renter_required
@require_POST
def pay_start(request, pk):
    bill = get_object_or_404(Bill.objects.select_related("tenancy__room__landlord", "tenancy__tenant"), pk=pk, tenancy__tenant=request.user)
    gateway = request.POST.get("gateway", "")
    if bill.status == Bill.PAID:
        messages.info(request, gettext("This bill is already paid."))
        return redirect("bill_detail", pk=pk)
    if gateway == "demo" and gw.simulator_enabled():
        creds = {"source": "simulator"}
    else:
        creds = gw.creds_for(bill.tenancy.room.landlord, gateway) if gateway in ("esewa", "khalti") else None
    if creds is None:
        messages.error(request, gettext("That payment method is not available for this landlord."))
        return redirect("bill_detail", pk=pk)
    try:
        amount = int(request.POST.get("amount", ""))
    except ValueError:
        amount = 0
    minimum = settings.PAYMENTS["MIN_AMOUNT"]
    if bill.balance < minimum:
        messages.error(request, gettext("The remaining balance is below %(v0)s %(minimum)s. Please pay it directly to your landlord.") % {"v0": settings.GBMS['CURRENCY'], "minimum": minimum})
        return redirect("bill_detail", pk=pk)
    if not (minimum <= amount <= bill.balance):
        messages.error(request, gettext("Enter an amount between %(minimum)s and %(balance)s.") % {"minimum": minimum, "balance": bill.balance})
        return redirect("bill_detail", pk=pk)
    key = f"paystart:{request.user.pk}"
    if cache.get(key, 0) >= 12:
        messages.error(request, gettext("Too many payment attempts. Please wait a few minutes."))
        return redirect("bill_detail", pk=pk)
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 3600)

    op = OnlinePayment.objects.create(bill=bill, payer=request.user, gateway=gateway, amount=amount, source=creds["source"])
    base = site_url(request)
    if gateway == "demo":
        return redirect("demo_gateway", ref=op.ref)
    if gateway == "esewa":
        action, fields = gw.esewa_build_form(
            creds, op, base + reverse("esewa_success", args=[op.ref]), base + reverse("esewa_failure", args=[op.ref]))
        resp = render(request, "payments/redirect.html", {"action": action, "fields": fields, "gateway": "eSewa", "op": op})
        resp["Cache-Control"] = "no-store"
        return resp
    try:
        phone = gw.valid_khalti_phone(getattr(request.user.profile, "phone", "").lstrip("+").removeprefix("977"))
        data = gw.khalti_initiate(
            creds, op, base + reverse("khalti_return", args=[op.ref]), base + "/",
            f"Rent {bill.month:%B %Y} - {bill.tenancy.room.title}",
            {"name": request.user.get_full_name() or request.user.username, "email": request.user.email, "phone": phone})
    except gw.GatewayError as e:
        log.warning("Khalti initiate failed: %s", e)
        engine.mark(op, OnlinePayment.FAILED, {"error": str(e)})
        messages.error(request, gettext("Could not start the Khalti payment right now. Please try again or pay another way."))
        return redirect("bill_detail", pk=pk)
    op.pidx = data["pidx"]
    op.save(update_fields=["pidx"])
    return redirect(data["payment_url"])


# ------------------------------------------------------------ callbacks
def esewa_success(request, ref):
    op = get_object_or_404(OnlinePayment, ref=ref, gateway=OnlinePayment.ESEWA)
    try:
        status = engine.verify_esewa(op, request.GET.get("data") or None)
    except gw.GatewayError as e:
        log.warning("eSewa verification problem for %s: %s", ref, e)
        messages.error(request, gettext("We could not verify this eSewa payment yet. If money was deducted it will be confirmed automatically."))
        return _back_to_bill(op)
    _report(request, op, status)
    return _back_to_bill(op)


def esewa_failure(request, ref):
    op = get_object_or_404(OnlinePayment, ref=ref, gateway=OnlinePayment.ESEWA)
    if op.status == OnlinePayment.INITIATED:
        engine.mark(op, OnlinePayment.CANCELED)
    _report(request, op, op.status if op.status != OnlinePayment.SUCCESS else OnlinePayment.SUCCESS)
    return _back_to_bill(op)


def khalti_return(request, ref):
    op = get_object_or_404(OnlinePayment, ref=ref, gateway=OnlinePayment.KHALTI)
    try:
        status = engine.verify_khalti(op)
    except gw.GatewayError as e:
        log.warning("Khalti verification problem for %s: %s", ref, e)
        op.refresh_from_db()
        if op.status == OnlinePayment.FAILED:  # e.g. amount mismatch: never downgrade a failure to "pending"
            _report(request, op, op.status)
        else:
            engine.mark(op, OnlinePayment.PENDING)
            messages.info(request, gettext("We are still confirming your Khalti payment. Use “Check status” in a moment."))
        return _back_to_bill(op)
    _report(request, op, status)
    return _back_to_bill(op)


@login_required
def demo_gateway(request, ref):
    """Built-in test gateway (development / sandbox only): lets you try the full payment flow without merchant keys."""
    if not gw.simulator_enabled():
        raise Http404
    op = get_object_or_404(OnlinePayment, ref=ref, gateway=OnlinePayment.DEMO, payer=request.user)
    if request.method == "POST":
        action = request.POST.get("action")
        if not op.is_open:
            return _back_to_bill(op)
        if action == "pay":
            engine.complete(op, f"DEMO-{op.ref[-8:].upper()}", {"simulated": True})
            _report(request, op, OnlinePayment.SUCCESS)
        elif action == "fail":
            engine.mark(op, OnlinePayment.FAILED, {"simulated": True})
            _report(request, op, OnlinePayment.FAILED)
        else:
            engine.mark(op, OnlinePayment.CANCELED, {"simulated": True})
            _report(request, op, OnlinePayment.CANCELED)
        return _back_to_bill(op)
    return render(request, "payments/demo_gateway.html", {"op": op, "bill": op.bill})


@login_required
@require_POST
def payment_check(request, pk):
    op = get_object_or_404(OnlinePayment.objects.select_related("bill__tenancy__room"), pk=pk)
    room = op.bill.tenancy.room
    if request.user.pk not in (op.payer_id, room.landlord_id):
        raise PermissionDenied
    if not op.is_open:
        return _back_to_bill(op)
    try:
        _report(request, op, engine.verify(op))
    except gw.GatewayError as e:
        log.warning("manual check failed %s: %s", op.ref, e)
        messages.warning(request, gettext("The gateway could not be reached. Try again shortly."))
    return _back_to_bill(op)


# ----------------------------------------------------- history / receipt
@login_required
def payments_list(request):
    u = request.user
    landlord = is_landlord(u)
    qs = Payment.objects.select_related("bill", "bill__tenancy", "bill__tenancy__room", "bill__tenancy__tenant")
    qs = qs.filter(bill__tenancy__room__landlord=u) if landlord else qs.filter(bill__tenancy__tenant=u)
    method = request.GET.get("method", "")
    if method in dict(Payment.METHODS):
        qs = qs.filter(method=method)
    today = timezone.localdate()
    totals = {
        "all": qs.aggregate(s=Sum("amount"))["s"] or 0,
        "month": qs.filter(paid_on__year=today.year, paid_on__month=today.month).aggregate(s=Sum("amount"))["s"] or 0,
        "online": qs.filter(method__in=["esewa", "khalti"]).aggregate(s=Sum("amount"))["s"] or 0,
    }
    ops = OnlinePayment.objects.filter(status__in=["initiated", "pending", "failed", "canceled"]).select_related("bill")
    ops = (ops.filter(bill__tenancy__room__landlord=u) if landlord else ops.filter(payer=u))[:8]
    ctx = {"payments": qs[:100], "totals": totals, "is_landlord_view": landlord, "method": method, "methods": Payment.METHODS, "attempts": ops}
    if landlord:
        ctx["pay_settings"] = PaymentSettings.objects.filter(landlord=u).first()
        ctx["gateways"] = gw.available_gateways(u)
    return render(request, "payments/list.html", ctx)


@login_required
def receipt(request, pk):
    pay = get_object_or_404(Payment.objects.select_related("bill", "bill__tenancy", "bill__tenancy__room", "bill__tenancy__room__landlord", "bill__tenancy__tenant"), pk=pk)
    t = pay.bill.tenancy
    if request.user.pk not in (t.tenant_id, t.room.landlord_id):
        raise PermissionDenied
    return render(request, "payments/receipt.html", {"p": pay, "bill": pay.bill, "t": t})


# ------------------------------------------------- landlord: settings, export
@landlord_required
def payment_settings(request):
    ps, _ = PaymentSettings.objects.get_or_create(landlord=request.user)
    form = PaymentSettingsForm(request.POST or None, instance=ps)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, gettext("Payment settings saved."))
            return redirect("payment_settings")
        messages.error(request, gettext("Please fix the errors below."))
    return render(request, "payments/settings.html", {
        "form": form, "ps": ps, "simulator": gw.simulator_enabled(), "gateways_keys": {g["key"]: True for g in gw.available_gateways(request.user)}, "mode": settings.PAYMENTS["MODE"],
        "esewa_own": bool(ps.esewa_merchant_code and ps.esewa_secret), "khalti_own": bool(ps.khalti_secret),
        "site_url": site_url(request),
    })


def _safe(v):
    """Neutralise spreadsheet formula injection."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


@landlord_required
def export_csv(request):
    kind = request.GET.get("kind", "payments")
    month = request.GET.get("month", "")
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="gbms-{kind}-{month or "all"}.csv"'
    resp.write("\ufeff")
    w = csv.writer(resp)
    y = m = None
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            date(y, m, 1)
        except ValueError:
            y = m = None
    if kind == "bills":
        qs = Bill.objects.filter(tenancy__room__landlord=request.user).select_related("tenancy__tenant", "tenancy__room")
        if y:
            qs = qs.filter(month__year=y, month__month=m)
        w.writerow(["Month", "Tenant", "Room", "Due date", "Total", "Paid", "Balance", "Status"])
        for b in qs:
            w.writerow([b.month.strftime("%Y-%m"), _safe(b.tenancy.tenant.get_full_name() or b.tenancy.tenant.username),
                        _safe(b.tenancy.room.title), b.due_date, b.total, b.paid_amount, b.balance, b.status])
    else:
        qs = Payment.objects.filter(bill__tenancy__room__landlord=request.user).select_related("bill__tenancy__tenant", "bill__tenancy__room")
        if y:
            qs = qs.filter(paid_on__year=y, paid_on__month=m)
        w.writerow(["Receipt", "Date", "Tenant", "Room", "Bill month", "Amount", "Method", "Reference", "Note"])
        for p in qs:
            t = p.bill.tenancy
            w.writerow([p.receipt_no, p.paid_on, _safe(t.tenant.get_full_name() or t.tenant.username), _safe(t.room.title),
                        p.bill.month.strftime("%Y-%m"), p.amount, p.get_method_display(), _safe(p.reference), _safe(p.note)])
    return resp
