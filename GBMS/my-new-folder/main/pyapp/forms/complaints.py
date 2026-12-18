
from django import forms

from pyapp.forms.base import Form, ModelForm
from pyapp.models import Complaint


class ComplaintForm(ModelForm):
    class Meta:
        model = Complaint
        fields = ["category", "description", "urgent", "photo"]
        widgets = {
            "category": forms.HiddenInput(),
            "description": forms.Textarea(attrs={"rows": 3}),
            "photo": forms.FileInput(attrs={"accept": "image/*"}),
        }


class ReplyForm(Form):
    body = forms.CharField(max_length=1000, widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Write a message..."}))


class StatusForm(Form):
    status = forms.ChoiceField(choices=Complaint.STATUS_CHOICES)
