"""Billing engine: creates monthly bills, computes electricity, sends reminders."""
from pyapp.core.i18n import D, Rs, T
from datetime import date

from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from pyapp.models import Bill, BillItem, Notification, Payment, Tenancy
from pyapp.services.notifications import notify


def _month_label(d):
    return d.strftime("%B %Y")


def _add_months(y, m, n):
    idx = y * 12 + (m - 1) + n
    return idx // 12, idx % 12 + 1


def build_bill(tenancy, year, month):
    """Create (once) the bill for the given month. Returns (bill, created)."""
    month_start = date(year, month, 1)
    existing = Bill.objects.filter(tenancy=tenancy, month=month_start).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            bill = Bill.objects.create(
                tenancy=tenancy, month=month_start, due_date=tenancy.due_date_for(year, month)
            )
            BillItem.objects.create(bill=bill, label="Room rent", amount=tenancy.monthly_rent, kind="rent")
            if tenancy.internet_fee:
                BillItem.objects.create(bill=bill, label="Internet", amount=tenancy.internet_fee, kind="internet")
            if tenancy.water_fee:
                BillItem.objects.create(bill=bill, label="Water", amount=tenancy.water_fee, kind="water")
            for c in tenancy.charges.filter(is_active=True):
                BillItem.objects.create(bill=bill, label=c.name, amount=c.amount, kind="other")
            if tenancy.electricity_mode == Tenancy.FIXED and tenancy.electricity_fixed:
                BillItem.objects.create(bill=bill, label="Electricity", amount=tenancy.electricity_fixed, kind="electricity")
            elif tenancy.electricity_mode == Tenancy.METERED:
                bill.needs_reading = True
                bill.prev_reading = tenancy.last_meter_reading
                bill.save(update_fields=["needs_reading", "prev_reading"])
            bill.recalc()
    except IntegrityError:
        return Bill.objects.get(tenancy=tenancy, month=month_start), False
    return bill, True


def announce_bill(bill):
    t = bill.tenancy
    url = reverse("bill_detail", args=[bill.pk])
    month, amount, due = D(bill.month, "F Y"), Rs(bill.total), D(bill.due_date, "d M")
    body = (T("%(amount)s is due on %(due)s. Electricity will be added after the meter reading.", amount=amount, due=due)
            if bill.needs_reading else T("%(amount)s is due on %(due)s.", amount=amount, due=due))
    notify(t.tenant, "bill", T("Rent bill for %(month)s", month=month), body, url)
    if bill.needs_reading:
        notify(
            t.room.landlord, "bill", T("Enter meter reading: %(name)s", name=t.tenant.get_full_name() or t.tenant.username),
            T("%(room)s - the %(month)s bill needs electricity units.", room=t.room.title, month=month), url,
        )


def set_meter_reading(bill, curr_reading):
    """Compute the electricity line from a meter reading. Returns the bill."""
    t = bill.tenancy
    prev = bill.prev_reading if bill.prev_reading is not None else t.last_meter_reading
    units = curr_reading - prev
    amount = round(units * float(t.electricity_rate))
    with transaction.atomic():
        bill.items.filter(kind="electricity").delete()
        BillItem.objects.create(
            bill=bill, label=f"Electricity ({units} units x {t.electricity_rate})", amount=amount, kind="electricity",
        )
        bill.prev_reading, bill.curr_reading, bill.needs_reading = prev, curr_reading, False
        bill.save(update_fields=["prev_reading", "curr_reading", "needs_reading"])
        bill.recalc()
        t.last_meter_reading = curr_reading
        t.save(update_fields=["last_meter_reading"])
    notify(
        t.tenant, "bill", T("Bill updated: %(month)s", month=D(bill.month, "F Y")),
        T("Electricity added. New total %(total)s.", total=Rs(bill.total)), reverse("bill_detail", args=[bill.pk]),
    )
    return bill


def record_payment(bill, amount, method, paid_on, note, user):
    pay = Payment.objects.create(bill=bill, amount=amount, method=method, paid_on=paid_on, note=note, recorded_by=user)
    bill.recalc()
    month = D(bill.month, "F Y")
    body = (T("%(amount)s recorded for %(month)s. The bill is fully paid.", amount=Rs(amount), month=month) if bill.status == Bill.PAID
            else T("%(amount)s recorded for %(month)s. Balance: %(balance)s.", amount=Rs(amount), month=month, balance=Rs(bill.balance)))
    notify(bill.tenancy.tenant, "bill", T("Payment received"), body, reverse("bill_detail", args=[bill.pk]))
    return pay


def run_billing_cycle(today=None):
    """Idempotent. Safe to call as often as you like (cron or the lazy middleware)."""
    today = today or timezone.localdate()
    cfg = settings.GBMS
    stats = {"created": 0, "overdue": 0, "reminders": 0}
    tenancies = Tenancy.objects.filter(is_active=True).select_related("room", "room__landlord", "tenant")
    for t in tenancies:
        # 1) create bills whose due date has arrived (catch up at most 2 months back)
        sy, sm = _add_months(today.year, today.month, -2)
        first = max((t.start_date.year, t.start_date.month), (sy, sm))
        y, m = first
        while (y, m) <= (today.year, today.month):
            due = t.due_date_for(y, m)
            if due <= today and due >= t.start_date:
                bill, created = build_bill(t, y, m)
                if created:
                    announce_bill(bill)
                    stats["created"] += 1
            y, m = _add_months(y, m, 1)

        # 2) heads-up a few days before the next due date
        n = cfg["BILL_REMINDER_DAYS_BEFORE"]
        ny, nm = (today.year, today.month)
        if t.due_date_for(ny, nm) <= today:
            ny, nm = _add_months(ny, nm, 1)
        nxt = t.due_date_for(ny, nm)
        if 0 < (nxt - today).days <= n:
            key = f"due-soon:{t.pk}:{nxt:%Y-%m}"
            if not Notification.objects.filter(user=t.tenant, key=key).exists():
                notify(
                    t.tenant, "bill", T("Rent due soon (%(month)s)", month=D(nxt, "F Y")),
                    T("About %(amount)s will be due on %(due)s.", amount=Rs(t.fixed_monthly_total), due=D(nxt, "d M")),
                    reverse("tenant_room"), key=key,
                )
                stats["reminders"] += 1

    # 3) overdue reminders (once per day)
    overdue = (
        Bill.objects.filter(tenancy__is_active=True, due_date__lt=today)
        .exclude(status=Bill.PAID)
        .exclude(last_overdue_notice=today)
        .select_related("tenancy__tenant", "tenancy__room__landlord")
    )
    for b in overdue:
        url = reverse("bill_detail", args=[b.pk])
        days = (today - b.due_date).days
        notify(
            b.tenancy.tenant, "bill", T("Overdue: %(month)s bill", month=D(b.month, "F Y")),
            T("%(amount)s is %(days)s day(s) overdue.", amount=Rs(b.balance), days=days), url,
        )
        if b.last_overdue_notice is None:
            t = b.tenancy
            notify(
                t.room.landlord, "bill", T("Overdue rent: %(name)s", name=t.tenant.get_full_name() or t.tenant.username),
                T("%(month)s - %(amount)s unpaid.", month=D(b.month, "F Y"), amount=Rs(b.balance)), url, email=False,
            )
        b.last_overdue_notice = today
        b.save(update_fields=["last_overdue_notice"])
        stats["overdue"] += 1
    try:  # confirm online payments whose customer never came back to the site
        from pyapp.services.payments import reconcile_pending

        stats["reconciled"] = reconcile_pending()
    except Exception:
        pass
    return stats
