from django.utils.translation import gettext_lazy
import calendar
from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q, Sum

from pyapp.models.rooms import Room


class Application(models.Model):
    PENDING, ACCEPTED, DECLINED = "pending", "accepted", "declined"
    STATUS_CHOICES = [(PENDING, gettext_lazy("Pending")), (ACCEPTED, gettext_lazy("Accepted")), (DECLINED, gettext_lazy("Declined"))]

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="applications")
    seeker = models.ForeignKey(User, on_delete=models.CASCADE, related_name="applications")
    message = models.TextField(max_length=500, blank=True)
    move_in_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("room", "seeker")
        ordering = ["-created_at"]


class TenancyRequest(models.Model):
    """An existing tenant asks to be linked to a landlord's room (by room code)."""

    PENDING, APPROVED, REJECTED = "pending", "approved", "rejected"
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="join_requests")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="join_requests")
    message = models.CharField(max_length=300, blank=True)
    status = models.CharField(
        max_length=10,
        choices=[(PENDING, gettext_lazy("Pending")), (APPROVED, gettext_lazy("Approved")), (REJECTED, gettext_lazy("Rejected"))],
        default=PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Tenancy(models.Model):
    METERED, FIXED, INCLUDED = "metered", "fixed", "included"
    ELEC_CHOICES = [
        (METERED, gettext_lazy("Metered (units x rate)")),
        (FIXED, gettext_lazy("Fixed monthly amount")),
        (INCLUDED, gettext_lazy("Included in rent")),
    ]
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="tenancies")
    tenant = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tenancies")
    start_date = models.DateField(default=date.today)
    end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    monthly_rent = models.PositiveIntegerField()
    security_deposit = models.PositiveIntegerField(default=0)
    due_day = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text=gettext_lazy("Day of month rent is due (1-28)"),
    )
    electricity_mode = models.CharField(max_length=10, choices=ELEC_CHOICES, default=METERED)
    electricity_rate = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0"), help_text=gettext_lazy("Rs per unit"))
    electricity_fixed = models.PositiveIntegerField(default=0)
    last_meter_reading = models.PositiveIntegerField(default=0)
    internet_fee = models.PositiveIntegerField(default=0)
    water_fee = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "-start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["room"], condition=Q(is_active=True), name="one_active_tenancy_per_room"
            )
        ]

    def __str__(self):
        return f"{self.tenant.username} @ {self.room.title}"

    @property
    def landlord(self):
        return self.room.landlord

    @property
    def extras_total(self):
        return self.charges.filter(is_active=True).aggregate(s=Sum("amount"))["s"] or 0

    @property
    def fixed_monthly_total(self):
        """Everything that is known in advance (without metered electricity)."""
        elec = self.electricity_fixed if self.electricity_mode == self.FIXED else 0
        return self.monthly_rent + self.internet_fee + self.water_fee + elec + self.extras_total

    def due_date_for(self, year, month):
        day = min(self.due_day, calendar.monthrange(year, month)[1])
        return date(year, month, day)


class TenancyCharge(models.Model):
    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="charges")
    name = models.CharField(max_length=60)
    amount = models.PositiveIntegerField()
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name}: {self.amount}"
