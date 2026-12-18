from django.utils.translation import gettext, gettext_lazy
from datetime import date

from django import forms
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from pyapp.forms.base import Form, ModelForm
from pyapp.models import (Application, Profile, Room, Tenancy, TenancyCharge)


class ApplicationForm(ModelForm):
    class Meta:
        model = Application
        fields = ["message", "move_in_date"]
        widgets = {
            "message": forms.Textarea(attrs={"rows": 3, "placeholder": "Introduce yourself (work/study, family size, how long you want to stay)..."}),
            "move_in_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean_move_in_date(self):
        d = self.cleaned_data.get("move_in_date")
        if d and d < date.today():
            raise ValidationError(gettext("Move-in date cannot be in the past."))
        return d


class JoinRoomForm(Form):
    code = forms.CharField(max_length=8, label=gettext_lazy("Room code"), widget=forms.TextInput(attrs={"placeholder": "e.g. K7P3QX", "autocomplete": "off"}))
    message = forms.CharField(max_length=300, required=False, widget=forms.TextInput(attrs={"placeholder": "Optional note to landlord"}))

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()


class TenancyForm(ModelForm):
    class Meta:
        model = Tenancy
        fields = [
            "start_date", "monthly_rent", "security_deposit", "due_day",
            "electricity_mode", "electricity_rate", "electricity_fixed", "last_meter_reading",
            "internet_fee", "water_fee", "notes",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def clean(self):
        d = super().clean()
        if d.get("electricity_mode") == Tenancy.METERED and not d.get("electricity_rate"):
            self.add_error("electricity_rate", gettext("Set the Rs/unit rate for metered electricity."))
        return d


class AddTenancyForm(TenancyForm):
    room = forms.ModelChoiceField(queryset=Room.objects.none())
    tenant_email = forms.EmailField(label=gettext_lazy("Tenant's registered email"))

    class Meta(TenancyForm.Meta):
        fields = ["room", "tenant_email"] + TenancyForm.Meta.fields

    def __init__(self, landlord, *a, **kw):
        super().__init__(*a, **kw)
        self.landlord = landlord
        self.fields["room"].queryset = Room.objects.filter(landlord=landlord).exclude(tenancies__is_active=True)
        self.order_fields(["room", "tenant_email"])

    def clean_tenant_email(self):
        email = self.cleaned_data["tenant_email"].strip().lower()
        user = User.objects.filter(email__iexact=email).select_related("profile").first()
        if user is None:
            raise ValidationError(gettext("No GBMS account with this email. Ask your tenant to register first."))
        if user.pk == self.landlord.pk or getattr(user.profile, "role", "") == Profile.LANDLORD:
            raise ValidationError(gettext("This account is a landlord account, not a tenant."))
        if Tenancy.objects.filter(tenant=user, is_active=True).exists():
            raise ValidationError(gettext("This person already has an active tenancy."))
        self.tenant = user
        return email


class ChargeForm(ModelForm):
    class Meta:
        model = TenancyCharge
        fields = ["name", "amount"]
        widgets = {"name": forms.TextInput(attrs={"placeholder": "e.g. Garbage, Parking, Cable TV"})}
