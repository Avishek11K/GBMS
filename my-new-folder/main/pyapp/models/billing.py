from django.utils.translation import gettext_lazy
from datetime import date

from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from pyapp.models.rentals import Tenancy


class Bill(models.Model):
    UNPAID, PARTIAL, PAID = "unpaid", "partial", "paid"
    STATUS_CHOICES = [(UNPAID, gettext_lazy("Unpaid")), (PARTIAL, gettext_lazy("Partially paid")), (PAID, gettext_lazy("Paid"))]

    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="bills")
    month = models.DateField(help_text=gettext_lazy("First day of the billing month"))
    due_date = models.DateField()
    total = models.PositiveIntegerField(default=0)
    paid_amount = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=8, choices=STATUS_CHOICES, default=UNPAID, db_index=True)
    needs_reading = models.BooleanField(default=False)
    prev_reading = models.PositiveIntegerField(null=True, blank=True)
    curr_reading = models.PositiveIntegerField(null=True, blank=True)
    payment_claimed = models.BooleanField(default=False)
    claim_note = models.CharField(max_length=200, blank=True)
    note = models.CharField(max_length=200, blank=True)
    due_notified = models.BooleanField(default=False)
    last_overdue_notice = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-month"]
        unique_together = ("tenancy", "month")

    @property
    def balance(self):
        return max(self.total - self.paid_amount, 0)

    @property
    def is_overdue(self):
        return self.status != self.PAID and self.due_date < timezone.localdate()

    @property
    def units(self):
        if self.curr_reading is not None and self.prev_reading is not None:
            return self.curr_reading - self.prev_reading
        return None

    def recalc(self, save=True):
        self.total = self.items.aggregate(s=Sum("amount"))["s"] or 0
        self.paid_amount = self.payments.aggregate(s=Sum("amount"))["s"] or 0
        if self.paid_amount >= self.total and self.total > 0:
            self.status = self.PAID
            self.payment_claimed = False
        elif self.paid_amount > 0:
            self.status = self.PARTIAL
        else:
            self.status = self.UNPAID
        if save:
            self.save()


class BillItem(models.Model):
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="items")
    label = models.CharField(max_length=80)
    amount = models.PositiveIntegerField()
    kind = models.CharField(max_length=12, default="other")  # rent|electricity|internet|water|other

    class Meta:
        ordering = ["id"]


class Payment(models.Model):
    METHODS = [("cash", gettext_lazy("Cash")), ("bank", gettext_lazy("Bank transfer")), ("esewa", gettext_lazy("eSewa")), ("khalti", gettext_lazy("Khalti")), ("demo", gettext_lazy("Test payment")), ("other", gettext_lazy("Other"))]
    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="payments")
    amount = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    method = models.CharField(max_length=8, choices=METHODS, default="cash")
    paid_on = models.DateField(default=date.today)
    note = models.CharField(max_length=200, blank=True)
    reference = models.CharField(max_length=80, blank=True, help_text=gettext_lazy("Gateway / bank reference"))
    recorded_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_on", "-id"]

    @property
    def receipt_no(self):
        return f"GBMS-{self.pk:06d}"

    @property
    def is_online(self):
        return self.method in ("esewa", "khalti", "demo")
