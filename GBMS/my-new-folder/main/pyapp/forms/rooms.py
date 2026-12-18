
from django.utils.translation import gettext, gettext_lazy
from django import forms
from django.core.exceptions import ValidationError

from pyapp.core.validators import validate_image
from pyapp.forms.base import Form, ModelForm
from pyapp.models import Room


class RoomForm(ModelForm):
    class Meta:
        model = Room
        exclude = ["landlord", "code", "views", "created_at", "updated_at"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5, "placeholder": "Describe the room, neighbourhood, rules, nearby places..."}),
            "available_from": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "title": forms.TextInput(attrs={"placeholder": "e.g. Sunny single room near Koteshwor"}),
            "address": forms.TextInput(attrs={"placeholder": "Tole / area, ward"}),
        }

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        for f in ("latitude", "longitude"):  # a room must be findable on the map
            self.fields[f].required = True
            self.fields[f].error_messages["required"] = "Drop a pin on the map to set the room location."

    def clean(self):
        d = super().clean()
        if not self.errors.get("latitude") and not self.errors.get("longitude"):
            if (d.get("latitude") is None) != (d.get("longitude") is None):
                raise ValidationError(gettext("Pick the location on the map (both latitude and longitude)."))
        return d


def validate_new_images(files, existing_count, limit):
    """Returns (valid_files, errors)."""
    errors, ok = [], []
    for f in files:
        if existing_count + len(ok) >= limit:
            errors.append(f"Maximum {limit} photos per room. Extra files were skipped.")
            break
        try:
            validate_image(f)
            forms.ImageField().clean(f)  # real image check via Pillow
            f.seek(0)
            ok.append(f)
        except ValidationError as e:
            errors.append(f"{f.name}: {e.messages[0]}")
    return ok, errors


class RoomFilterForm(Form):
    q = forms.CharField(required=False, max_length=80)
    category = forms.ChoiceField(required=False, choices=[("", gettext_lazy("All")), ("budget", gettext_lazy("Budget")), ("standard", gettext_lazy("Standard")), ("premium", gettext_lazy("Premium"))])
    min_price = forms.IntegerField(required=False, min_value=0)
    max_price = forms.IntegerField(required=False, min_value=0)
    status = forms.ChoiceField(required=False, choices=[("", gettext_lazy("Any"))] + Room.STATUS_CHOICES)
    room_type = forms.ChoiceField(required=False, choices=[("", gettext_lazy("Any"))] + Room.TYPE_CHOICES)
    preferred = forms.ChoiceField(required=False, choices=[("", gettext_lazy("Any"))] + Room.PREF_CHOICES)
    sort = forms.ChoiceField(required=False, choices=[("new", gettext_lazy("Newest")), ("low", gettext_lazy("Price: low to high")), ("high", gettext_lazy("Price: high to low"))])
    wifi = forms.BooleanField(required=False)
    furnished = forms.BooleanField(required=False)
    parking = forms.BooleanField(required=False)
    attached_bathroom = forms.BooleanField(required=False)
    hide_fixed = forms.BooleanField(required=False)
    # "near me / near a place" search
    lat = forms.FloatField(required=False, min_value=-90, max_value=90)
    lng = forms.FloatField(required=False, min_value=-180, max_value=180)
    radius = forms.TypedChoiceField(required=False, coerce=int, empty_value=5,
                                    choices=[(1, "1 km"), (2, "2 km"), (5, "5 km"), (10, "10 km"), (25, "25 km"), (50, "50 km")])
    near = forms.CharField(required=False, max_length=140)
