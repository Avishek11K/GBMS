from django.conf import settings
from django.views.decorators.http import require_POST
from django.views.i18n import set_language as django_set_language

from pyapp.models import Profile


@require_POST
def set_language(request):
    """Django's language switch + remember the choice on the user's profile (used for emails and notifications)."""
    response = django_set_language(request)
    lang = request.POST.get("language")
    if request.user.is_authenticated and lang in dict(settings.LANGUAGES):
        Profile.objects.filter(user=request.user).update(language=lang)
    return response
