from django.utils.translation import gettext, gettext_lazy
from datetime import date

from django import forms
from django.core.exceptions import ValidationError

from pyapp.forms.base import Form, ModelForm
from pyapp.models import Payment


class MeterForm(Form):
    curr_reading = forms.IntegerField(min_value=0, label=gettext_lazy("Current meter reading"))


class ItemForm(Form):
    label = forms.CharField(max_length=80)
    amount = forms.IntegerField(min_value=1)


class PaymentForm(ModelForm):
    class Meta:
        model = Payment
        fields = ["amount", "method", "paid_on", "note"]
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class ClaimForm(Form):
    note = forms.CharField(max_length=200, required=False, widget=forms.TextInput(attrs={"placeholder": "e.g. Paid via eSewa, ref 12345"}))


class MonthForm(Form):
    month = forms.CharField(max_length=7)  # yyyy-mm

    def clean_month(self):
        try:
            y, m = self.cleaned_data["month"].split("-")
            y, m = int(y), int(m)
            date(y, m, 1)
        except Exception:
            raise ValidationError(gettext("Choose a valid month."))
        return y, m
