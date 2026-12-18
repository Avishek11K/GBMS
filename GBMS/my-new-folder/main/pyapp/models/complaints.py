
from django.utils.translation import gettext_lazy
from django.contrib.auth.models import User
from django.db import models

from pyapp.core.uploads import upload_to
from pyapp.core.validators import validate_image
from pyapp.models.rentals import Tenancy


def complaint_path(instance, filename):
    return upload_to("complaints", filename)


QUICK_PROBLEMS = [
    # key, label, icon, preset description
    ("water_leak", gettext_lazy("Water leaking"), "bi-droplet-half", gettext_lazy("Water is leaking and needs fixing.")),
    ("no_water", gettext_lazy("No water supply"), "bi-droplet", gettext_lazy("There is no water supply.")),
    ("electricity", gettext_lazy("Electricity / light"), "bi-lightning-charge", gettext_lazy("Electricity or lighting problem in the room.")),
    ("internet", gettext_lazy("Internet down"), "bi-wifi-off", gettext_lazy("The internet is not working.")),
    ("plumbing", gettext_lazy("Tap / toilet / drain"), "bi-tools", gettext_lazy("Tap, toilet or drain needs repair.")),
    ("lock", gettext_lazy("Door / lock / window"), "bi-key", gettext_lazy("Door, lock or window is damaged.")),
    ("cleaning", gettext_lazy("Cleaning / garbage"), "bi-trash3", gettext_lazy("Cleaning or garbage disposal issue.")),
    ("noise", gettext_lazy("Noise / neighbours"), "bi-volume-up", gettext_lazy("Noise or neighbour disturbance.")),
    ("other", gettext_lazy("Something else"), "bi-three-dots", ""),
]


class Complaint(models.Model):
    OPEN, IN_PROGRESS, RESOLVED = "open", "in_progress", "resolved"
    STATUS_CHOICES = [(OPEN, gettext_lazy("Open")), (IN_PROGRESS, gettext_lazy("In progress")), (RESOLVED, gettext_lazy("Resolved"))]
    CATEGORY_CHOICES = [(k, label) for k, label, _i, _d in QUICK_PROBLEMS]

    tenancy = models.ForeignKey(Tenancy, on_delete=models.CASCADE, related_name="complaints")
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES, default="other")
    description = models.TextField(max_length=1000)
    urgent = models.BooleanField(default=False)
    photo = models.ImageField(upload_to=complaint_path, blank=True, validators=[validate_image])
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=OPEN, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def title(self):
        return dict(self.CATEGORY_CHOICES).get(self.category, "Problem")

    @property
    def icon(self):
        return next((i for k, _l, i, _d in QUICK_PROBLEMS if k == self.category), "bi-exclamation-circle")

    @property
    def room(self):
        return self.tenancy.room

    @property
    def landlord(self):
        return self.tenancy.room.landlord

    @property
    def tenant(self):
        return self.tenancy.tenant


class ComplaintMessage(models.Model):
    complaint = models.ForeignKey(Complaint, on_delete=models.CASCADE, related_name="thread")
    author = models.ForeignKey(User, on_delete=models.CASCADE)
    body = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
