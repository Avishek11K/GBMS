from django.utils.translation import gettext
import os
import re

from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
PHONE_RE = re.compile(r"^\+?\d{7,15}$")


def validate_image(f):
    """Size + extension check (ImageField itself verifies the bytes are a real image)."""
    max_mb = settings.GBMS["MAX_UPLOAD_MB"]
    if f.size > max_mb * 1024 * 1024:
        raise ValidationError(gettext("Image too large. Maximum size is %(max_mb)s MB.") % {"max_mb": max_mb})
    ext = os.path.splitext(f.name)[1].lower()
    if ext not in ALLOWED_IMAGE_EXT:
        raise ValidationError(gettext("Only JPG, PNG or WEBP images are allowed."))


def normalize_phone(value):
    """Strip spaces/dashes/brackets; return cleaned value or raise ValidationError."""
    cleaned = re.sub(r"[\s\-()]", "", value or "")
    if not PHONE_RE.match(cleaned):
        raise ValidationError(gettext("Enter a valid phone number (7-15 digits, e.g. 98XXXXXXXX or +97798XXXXXXXX)."))
    return cleaned
