from django.utils.translation import gettext_lazy
import secrets

from django.conf import settings
from django.contrib.auth.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse

from pyapp.core.uploads import upload_to
from pyapp.core.validators import validate_image


def room_image_path(instance, filename):
    return upload_to("rooms", filename)


class Room(models.Model):
    AVAILABLE, DISCUSS, BOOKED, FIXED = "available", "discuss", "booked", "fixed"
    STATUS_CHOICES = [
        (AVAILABLE, gettext_lazy("Available")),
        (DISCUSS, gettext_lazy("Discuss")),
        (BOOKED, gettext_lazy("Booked")),
        (FIXED, gettext_lazy("Fixed")),
    ]
    STATUS_HELP = {
        AVAILABLE: gettext_lazy("Open for anyone to apply or message."),
        DISCUSS: gettext_lazy("Landlord is talking with someone. Others can still message."),
        BOOKED: gettext_lazy("Someone is booking it. Others can only join as a backup."),
        FIXED: gettext_lazy("Finalised with a tenant. Nobody else can apply or message."),
    }
    TYPE_CHOICES = [
        ("room", gettext_lazy("Single room")),
        ("flat", gettext_lazy("Flat / Apartment")),
        ("house", gettext_lazy("Full house")),
        ("hostel", gettext_lazy("Hostel / PG")),
    ]
    PREF_CHOICES = [
        ("any", gettext_lazy("Anyone")),
        ("male", gettext_lazy("Male only")),
        ("female", gettext_lazy("Female only")),
        ("family", gettext_lazy("Family")),
        ("student", gettext_lazy("Students")),
        ("professional", gettext_lazy("Working professionals")),
    ]

    code = models.CharField(max_length=8, unique=True, editable=False)
    landlord = models.ForeignKey(User, on_delete=models.CASCADE, related_name="rooms")
    title = models.CharField(max_length=120)
    description = models.TextField()
    room_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default="room")
    price = models.PositiveIntegerField(gettext_lazy("Monthly rent"), validators=[MinValueValidator(1)])
    deposit = models.PositiveIntegerField(gettext_lazy("Security deposit"), default=0)
    address = models.CharField(max_length=200)
    city = models.CharField(max_length=80, blank=True)
    latitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-90), MaxValueValidator(90)])
    longitude = models.FloatField(null=True, blank=True, validators=[MinValueValidator(-180), MaxValueValidator(180)])
    bedrooms = models.PositiveSmallIntegerField(default=1)
    bathrooms = models.PositiveSmallIntegerField(default=1)
    floor = models.CharField(max_length=20, blank=True)
    furnished = models.BooleanField(default=False)
    attached_bathroom = models.BooleanField(default=False)
    wifi = models.BooleanField(gettext_lazy("Internet available"), default=False)
    water_24h = models.BooleanField(gettext_lazy("24h water"), default=False)
    parking = models.BooleanField(default=False)
    balcony = models.BooleanField(default=False)
    pets_allowed = models.BooleanField(default=False)
    preferred_tenant = models.CharField(max_length=12, choices=PREF_CHOICES, default="any")
    available_from = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=AVAILABLE, db_index=True)
    views = models.PositiveIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.code:
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            while True:
                code = "".join(secrets.choice(alphabet) for _ in range(6))
                if not Room.objects.filter(code=code).exists():
                    self.code = code
                    break
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("room_detail", args=[self.pk])

    @property
    def status_help(self):
        return self.STATUS_HELP.get(self.status, "")

    @property
    def can_receive_requests(self):
        return self.status != self.FIXED

    @property
    def price_category_label(self):
        return {"budget": gettext_lazy("Budget"), "standard": gettext_lazy("Standard"), "premium": gettext_lazy("Premium")}[self.price_category]

    @property
    def price_category(self):
        cfg = settings.GBMS
        if self.price <= cfg["PRICE_BUDGET_MAX"]:
            return "budget"
        if self.price <= cfg["PRICE_STANDARD_MAX"]:
            return "standard"
        return "premium"

    @property
    def cover(self):
        imgs = list(self.images.all())
        for i in imgs:
            if i.is_cover:
                return i
        return imgs[0] if imgs else None

    @property
    def has_location(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def current_tenancy(self):
        return self.tenancies.filter(is_active=True).select_related("tenant").first()

    @property
    def amenities(self):
        pairs = [
            ("furnished", gettext_lazy("Furnished"), "bi-lamp"),
            ("attached_bathroom", gettext_lazy("Attached bathroom"), "bi-badge-wc"),
            ("wifi", gettext_lazy("Internet"), "bi-wifi"),
            ("water_24h", gettext_lazy("24h water"), "bi-droplet"),
            ("parking", gettext_lazy("Parking"), "bi-p-square"),
            ("balcony", gettext_lazy("Balcony"), "bi-building"),
            ("pets_allowed", gettext_lazy("Pets allowed"), "bi-emoji-smile"),
        ]
        return [(label, icon) for field, label, icon in pairs if getattr(self, field)]


class RoomImage(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to=room_image_path, validators=[validate_image])
    is_cover = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_cover", "id"]


class Favorite(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="favorites")
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="favorited_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "room")
        ordering = ["-created_at"]
