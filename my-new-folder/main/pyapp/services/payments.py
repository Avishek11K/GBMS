"""Online-payment engine: start, verify and complete payments (idempotent)."""
from pyapp.core.i18n import D, Rs, T
import json
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils.translation import gettext
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from pyapp.services import gateways as gw
from pyapp.models import OnlinePayment, Payment
from pyapp.services.notifications import notify

log = logging.getLogger(__name__)


def _money(n):
    return f"{settings.GBMS['CURRENCY']} {n:,}"


def complete(op, gateway_txn_id, raw):
    """Mark success and credit the bill exactly once. Returns (op, newly_completed)."""
    with transaction.atomic():
        op = OnlinePayment.objects.select_for_update().select_related(
            "bill", "bill__tenancy", "bill__tenancy__room", "bill__tenancy__room__landlord", "payer").get(pk=op.pk)
        if op.status == OnlinePayment.SUCCESS:
            return op, False
        label = op.get_gateway_display()
        pay = Payment.objects.create(
            bill=op.bill, amount=op.amount, method=op.gateway, paid_on=timezone.localdate(),
            note=gettext("Paid online via %(label)s") % {"label": label}, reference=str(gateway_txn_id)[:80], recorded_by=op.payer)
        op.status, op.gateway_txn_id, op.completed_at, op.payment = OnlinePayment.SUCCESS, str(gateway_txn_id)[:80], timezone.now(), pay
        op.raw = json.dumps(raw)[:4000]
        op.save()
        op.bill.recalc()
    bill, landlord = op.bill, op.bill.tenancy.room.landlord
    url = reverse("bill_detail", args=[bill.pk])
    notify(op.payer, "bill", T("Payment successful"),
           T("%(amount)s paid via %(label)s. Receipt %(receipt)s.", amount=Rs(op.amount), label=label, receipt=pay.receipt_no),
           reverse("receipt", args=[pay.pk]))
    body = (T("%(amount)s via %(label)s for %(month)s (fully paid).", amount=Rs(op.amount), label=label, month=D(bill.month, "F Y"))
            if bill.status == "paid" else
            T("%(amount)s via %(label)s for %(month)s (balance %(balance)s).", amount=Rs(op.amount), label=label,
              month=D(bill.month, "F Y"), balance=Rs(bill.balance)))
    notify(landlord, "bill", T("Rent received online: %(name)s", name=op.payer.get_full_name() or op.payer.username), body, url)
    return op, True


def mark(op, status, raw=None):
    if op.status == OnlinePayment.SUCCESS:
        return op
    op.status = status
    if raw is not None:
        op.raw = json.dumps(raw)[:4000]
    op.save(update_fields=["status", "raw"])
    return op


def verify_esewa(op, data_b64=None):
    """Returns the resulting status string. Never trusts the browser alone."""
    creds = gw.creds_for_op(op)
    if creds is None:
        raise gw.GatewayError("eSewa is no longer configured for this landlord.")
    if op.status == OnlinePayment.SUCCESS:
        return op.status
    payload = None
    if data_b64:
        payload = gw.esewa_decode_callback(data_b64, creds)  # raises if forged
        if payload["transaction_uuid"] != op.ref or payload["product_code"] != creds["code"]:
            raise gw.GatewayError("eSewa response does not match this payment.")
        if gw.parse_amount(payload["total_amount"]) != Decimal(op.amount):
            raise gw.GatewayError("Amount mismatch.")
        if payload["status"] == "COMPLETE":
            try:  # double-check with eSewa; accept the signed result if their status API is unreachable
                st = gw.esewa_status(creds, op)
                if st.get("status") not in (None, "COMPLETE"):
                    mark(op, OnlinePayment.PENDING, st)
                    return OnlinePayment.PENDING
            except gw.GatewayError:
                log.warning("eSewa status API unreachable; accepting signed callback for %s", op.ref)
            complete(op, payload.get("transaction_code") or op.ref, payload)
            return OnlinePayment.SUCCESS
    # no/unsuccessful callback payload -> ask eSewa directly
    st = gw.esewa_status(creds, op)
    status = st.get("status")
    if status == "COMPLETE":
        complete(op, st.get("ref_id") or op.ref, st)
        return OnlinePayment.SUCCESS
    if status in ("PENDING", "AMBIGUOUS"):
        mark(op, OnlinePayment.PENDING, st)
        return OnlinePayment.PENDING
    mark(op, OnlinePayment.CANCELED if status == "CANCELED" else OnlinePayment.FAILED, st)
    return op.status


def verify_khalti(op):
    creds = gw.creds_for_op(op)
    if creds is None:
        raise gw.GatewayError("Khalti is no longer configured for this landlord.")
    if op.status == OnlinePayment.SUCCESS:
        return op.status
    if not op.pidx:
        mark(op, OnlinePayment.FAILED)
        return op.status
    data = gw.khalti_lookup(creds, op.pidx)
    status = data.get("status")
    if status == "Completed":
        if int(data.get("total_amount", -1)) != op.amount * 100:
            mark(op, OnlinePayment.FAILED, data)
            raise gw.GatewayError("Amount mismatch.")
        complete(op, data.get("transaction_id") or data.get("tidx") or op.pidx, data)
        return OnlinePayment.SUCCESS
    if status in ("Pending", "Initiated"):
        mark(op, OnlinePayment.PENDING if status == "Pending" else op.status, data)
        return op.status
    mark(op, OnlinePayment.CANCELED if status == "User canceled" else OnlinePayment.FAILED, data)
    return op.status


def verify(op):
    if op.gateway == OnlinePayment.DEMO:
        return op.status  # the simulator completes synchronously
    return verify_esewa(op) if op.gateway == OnlinePayment.ESEWA else verify_khalti(op)


def reconcile_pending(limit=20):
    """Re-check payments that were started but never confirmed (user closed the tab, network blip...)."""
    cutoff = timezone.now() - timedelta(minutes=3)
    n = 0
    qs = OnlinePayment.objects.filter(status__in=[OnlinePayment.INITIATED, OnlinePayment.PENDING], created_at__lt=cutoff).exclude(gateway=OnlinePayment.DEMO)
    for op in qs.select_related("bill__tenancy__room__landlord")[:limit]:
        try:
            if verify(op) == OnlinePayment.SUCCESS:
                n += 1
        except gw.GatewayError:
            continue
        except Exception:
            log.exception("reconcile failed for %s", op.ref)
    # give up on abandoned attempts after a day
    OnlinePayment.objects.filter(status=OnlinePayment.INITIATED, created_at__lt=timezone.now() - timedelta(days=1)).update(status=OnlinePayment.CANCELED)
    return n
