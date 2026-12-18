from django.utils.translation import gettext_lazy
import uuid

from django.contrib.auth.models import User
from django.db import models

from pyapp.models.billing import Bill, Payment


class PaymentSettings(models.Model):
    """Landlord's payout details + (encrypted) merchant keys for online payments."""

    landlord = models.OneToOneField(User, on_delete=models.CASCADE, related_name="payment_settings")
    esewa_id = models.CharField(gettext_lazy("eSewa ID (for manual transfer)"), max_length=30, blank=True)
    khalti_id = models.CharField(gettext_lazy("Khalti ID (for manual transfer)"), max_length=30, blank=True)
    bank_details = models.TextField(gettext_lazy("Bank / other payment details"), max_length=500, blank=True)
    esewa_merchant_code = models.CharField(gettext_lazy("eSewa merchant (product) code"), max_length=40, blank=True)
    esewa_secret_enc = models.TextField(blank=True)
    khalti_secret_enc = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Payment settings of {self.landlord}"

    @property
    def esewa_secret(self):
        from pyapp.core.crypto import decrypt
        return decrypt(self.esewa_secret_enc)

    @property
    def khalti_secret(self):
        from pyapp.core.crypto import decrypt
        return decrypt(self.khalti_secret_enc)

    def set_esewa_secret(self, plain):
        from pyapp.core.crypto import encrypt
        self.esewa_secret_enc = encrypt(plain)

    def set_khalti_secret(self, plain):
        from pyapp.core.crypto import encrypt
        self.khalti_secret_enc = encrypt(plain)

    @property
    def has_manual_details(self):
        return bool(self.esewa_id or self.khalti_id or self.bank_details)


class OnlinePayment(models.Model):
    ESEWA, KHALTI = "esewa", "khalti"
    DEMO = "demo"
    GATEWAYS = [(ESEWA, gettext_lazy("eSewa")), (KHALTI, gettext_lazy("Khalti")), (DEMO, gettext_lazy("Test gateway"))]
    INITIATED, PENDING, SUCCESS, FAILED, CANCELED = "initiated", "pending", "success", "failed", "canceled"
    STATUS_CHOICES = [(INITIATED, gettext_lazy("Started")), (PENDING, gettext_lazy("Verifying")), (SUCCESS, gettext_lazy("Paid")), (FAILED, gettext_lazy("Failed")), (CANCELED, gettext_lazy("Cancelled"))]

    bill = models.ForeignKey(Bill, on_delete=models.CASCADE, related_name="online_payments")
    payer = models.ForeignKey(User, on_delete=models.CASCADE, related_name="online_payments")
    gateway = models.CharField(max_length=8, choices=GATEWAYS)
    amount = models.PositiveIntegerField(help_text=gettext_lazy("Rupees"))
    ref = models.CharField(max_length=40, unique=True, editable=False)  # eSewa transaction_uuid / Khalti purchase_order_id
    pidx = models.CharField(max_length=80, blank=True)
    gateway_txn_id = models.CharField(max_length=80, blank=True)
    source = models.CharField(max_length=10, default="own")  # own = landlord's merchant keys | platform
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=INITIATED, db_index=True)
    raw = models.TextField(blank=True)
    payment = models.OneToOneField(Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="online")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.ref:
            self.ref = f"GB{uuid.uuid4().hex[:20]}"
        super().save(*args, **kwargs)

    @property
    def is_open(self):
        return self.status in (self.INITIATED, self.PENDING)
