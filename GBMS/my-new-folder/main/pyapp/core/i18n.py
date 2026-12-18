"""Small i18n helpers.

T(msgid, **params) is a *deferred* translation used for notifications: the text is translated later,
in the language of the person who receives it (see services/notifications.py), not of the person who triggered it.
"""
from django.conf import settings
from django.utils import translation


class T:
    def __init__(self, msgid, **params):
        self.msgid, self.params = msgid, params

    def resolve(self, lang=None):
        ctx = translation.override(lang) if lang else translation.override(translation.get_language())
        with ctx:
            text = translation.gettext(self.msgid)
            return text % self.params if self.params else text

    def __str__(self):
        return self.resolve()


def user_language(user):
    try:
        lang = user.profile.language
    except Exception:
        return settings.LANGUAGE_CODE
    return lang if lang in dict(settings.LANGUAGES) else settings.LANGUAGE_CODE


def text_for(user, value):
    """Resolve a T() (or plain string) in the language of `user`."""
    return value.resolve(user_language(user)) if isinstance(value, T) else str(value)


class D:
    """A date rendered in the *recipient's* language (month names etc.). D(date, "F Y")."""

    def __init__(self, value, fmt):
        self.value, self.fmt = value, fmt

    def __str__(self):
        from django.utils import dateformat
        return dateformat.format(self.value, self.fmt)


class Rs:
    """Money rendered with the currency symbol of the recipient's language."""

    def __init__(self, amount):
        self.amount = amount

    def __str__(self):
        return f"{translation.gettext(settings.GBMS['CURRENCY'])} {int(self.amount):,}"
