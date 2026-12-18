
from django.utils.translation import gettext_lazy
from django.contrib.auth.models import User
from django.db import models

from pyapp.core.uploads import upload_to
from pyapp.core.validators import validate_image


def avatar_path(instance, filename):
    return upload_to("avatars", filename)


class Profile(models.Model):
    LANDLORD, ROOMSEEKER, TENANT = "landlord", "roomseeker", "tenant"
    ROLE_CHOICES = [
        (LANDLORD, gettext_lazy("Landlord")),
        (ROOMSEEKER, gettext_lazy("Room Seeker")),
        (TENANT, gettext_lazy("Tenant (already renting)")),
    ]
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=12, choices=ROLE_CHOICES, default=ROOMSEEKER)
    phone = models.CharField(max_length=20, blank=True)
    photo = models.ImageField(upload_to=avatar_path, blank=True, validators=[validate_image])
    bio = models.TextField(max_length=500, blank=True)
    address = models.CharField(max_length=200, blank=True)
    occupation = models.CharField(max_length=100, blank=True)
    emergency_name = models.CharField(max_length=100, blank=True)
    emergency_phone = models.CharField(max_length=20, blank=True)
    email_verified = models.BooleanField(default=False)
    language = models.CharField(max_length=5, default="en")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.display_name} ({self.role})"

    @property
    def is_landlord(self):
        return self.role == self.LANDLORD

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def initials(self):
        parts = self.display_name.split()
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def completeness(self):
        fields = [self.phone, self.photo, self.bio, self.address, self.occupation, self.emergency_phone]
        return int(100 * sum(1 for f in fields if f) / len(fields))
