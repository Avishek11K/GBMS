
from django.utils.translation import gettext
from django import forms
from django.core.exceptions import ValidationError

from pyapp.core.validators import normalize_phone


class StyledForm:
    """Adds our CSS classes to every widget."""

    def _style(self):
        for f in self.fields.values():
            w = f.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "check")
            elif isinstance(w, forms.RadioSelect):
                continue
            elif isinstance(w, forms.FileInput):
                w.attrs.setdefault("class", "file")
            else:
                w.attrs.setdefault("class", "input")
            if isinstance(w, forms.Textarea):
                w.attrs.setdefault("rows", 4)


class Form(StyledForm, forms.Form):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


class ModelForm(StyledForm, forms.ModelForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._style()


def clean_phone_field(value, required=False):
    if not value:
        if required:
            raise ValidationError(gettext("Phone number is required."))
        return ""
    return normalize_phone(value)
