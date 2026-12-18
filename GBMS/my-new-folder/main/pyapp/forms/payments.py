
from django.utils.translation import gettext, gettext_lazy
from django import forms

from pyapp.forms.base import ModelForm
from pyapp.models import PaymentSettings


class PaymentSettingsForm(ModelForm):
    esewa_secret = forms.CharField(
        required=False, label=gettext_lazy("eSewa secret key"), widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text=gettext_lazy("Leave blank to keep the saved key. Stored encrypted."))
    khalti_secret = forms.CharField(
        required=False, label=gettext_lazy("Khalti live secret key"), widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text=gettext_lazy("Leave blank to keep the saved key. Stored encrypted."))
    clear_esewa = forms.BooleanField(required=False, label=gettext_lazy("Remove saved eSewa merchant keys"))
    clear_khalti = forms.BooleanField(required=False, label=gettext_lazy("Remove saved Khalti key"))

    class Meta:
        model = PaymentSettings
        fields = ["esewa_id", "khalti_id", "bank_details", "esewa_merchant_code"]
        widgets = {"bank_details": forms.Textarea(attrs={"rows": 3, "placeholder": "Bank name, account name, account number, branch..."})}

    def clean(self):
        d = super().clean()
        code, secret = (d.get("esewa_merchant_code") or "").strip(), (d.get("esewa_secret") or "").strip()
        if secret and not code:
            self.add_error("esewa_merchant_code", gettext("Enter your eSewa merchant (product) code together with the secret key."))
        if code and not secret and not d.get("clear_esewa") and not self.instance.esewa_secret:
            self.add_error("esewa_secret", gettext("Enter the eSewa secret key for this merchant code."))
        return d

    def save(self, commit=True):
        ps = super().save(commit=False)
        d = self.cleaned_data
        if d.get("clear_esewa"):
            ps.esewa_merchant_code, ps.esewa_secret_enc = "", ""
        elif d.get("esewa_secret"):
            ps.set_esewa_secret(d["esewa_secret"].strip())
        if d.get("clear_khalti"):
            ps.khalti_secret_enc = ""
        elif d.get("khalti_secret"):
            ps.set_khalti_secret(d["khalti_secret"].strip())
        if commit:
            ps.save()
        return ps
