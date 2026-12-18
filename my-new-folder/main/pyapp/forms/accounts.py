
from django.utils.translation import gettext, gettext_lazy
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from pyapp.forms.base import Form, ModelForm, clean_phone_field
from pyapp.models import Profile


class RegisterForm(Form):
    full_name = forms.CharField(max_length=80, label=gettext_lazy("Full name"),
                                widget=forms.TextInput(attrs={"autocomplete": "name", "placeholder": "e.g. Sita Sharma"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com"}))
    phone = forms.CharField(max_length=20, widget=forms.TextInput(attrs={"autocomplete": "tel", "placeholder": "98XXXXXXXX"}))
    role = forms.ChoiceField(choices=Profile.ROLE_CHOICES, widget=forms.RadioSelect, initial=Profile.ROOMSEEKER)
    password1 = forms.CharField(label=gettext_lazy("Password"), widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label=gettext_lazy("Confirm password"), widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise ValidationError(gettext("An account with this email already exists. Try logging in."))
        return email

    def clean_phone(self):
        return clean_phone_field(self.cleaned_data.get("phone"), required=True)

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name) < 2:
            raise ValidationError(gettext("Please enter your full name."))
        return name

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", gettext("Passwords do not match."))
        elif p1:
            probe = User(username=data.get("email", ""), email=data.get("email", ""), first_name=data.get("full_name", ""))
            try:
                validate_password(p1, probe)
            except ValidationError as e:
                self.add_error("password1", e)
        return data

    @transaction.atomic
    def save(self):
        d = self.cleaned_data
        first, _, last = d["full_name"].partition(" ")
        user = User.objects.create_user(username=d["email"], email=d["email"], password=d["password1"],
                                        first_name=first[:150], last_name=last[:150])
        Profile.objects.create(user=user, role=d["role"], phone=d["phone"])
        return user


class LoginForm(Form):
    identifier = forms.CharField(label=gettext_lazy("Email"), max_length=150,
                                 widget=forms.TextInput(attrs={"autocomplete": "username", "placeholder": "you@example.com", "autofocus": True}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class ProfileForm(ModelForm):
    full_name = forms.CharField(max_length=80)
    remove_photo = forms.BooleanField(required=False, label=gettext_lazy("Remove current photo"))

    class Meta:
        model = Profile
        fields = ["photo", "phone", "bio", "address", "occupation", "emergency_name", "emergency_phone"]
        widgets = {"photo": forms.FileInput(attrs={"accept": "image/*"}), "bio": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["full_name"].initial = self.instance.user.get_full_name()
        self.order_fields(["full_name", "photo", "remove_photo", "phone", "occupation", "address", "bio", "emergency_name", "emergency_phone"])

    def clean_phone(self):
        return clean_phone_field(self.cleaned_data.get("phone"), required=True)

    def clean_emergency_phone(self):
        return clean_phone_field(self.cleaned_data.get("emergency_phone"))

    def save(self, commit=True):
        profile = super().save(commit=False)
        if self.cleaned_data.get("remove_photo") and not self.files.get("photo"):
            profile.photo.delete(save=False)
            profile.photo = ""
        first, _, last = self.cleaned_data["full_name"].strip().partition(" ")
        u = profile.user
        u.first_name, u.last_name = first[:150], last[:150]
        if commit:
            u.save(update_fields=["first_name", "last_name"])
            profile.save()
        return profile
