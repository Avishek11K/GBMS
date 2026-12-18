from django.utils.translation import gettext
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import PasswordChangeView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from pyapp.forms import ProfileForm
from pyapp.core.permissions import get_profile


@login_required
def profile_view(request):
    profile = get_profile(request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, gettext("Profile updated."))
            return redirect("profile")
        messages.error(request, gettext("Please fix the errors below."))
    return render(request, "profile/profile.html", {"form": form, "profile_obj": profile})


class ChangePassword(PasswordChangeView):
    template_name = "profile/password.html"
    success_url = reverse_lazy("profile")

    def form_valid(self, form):
        messages.success(self.request, gettext("Password changed. Other sessions were kept safe."))
        return super().form_valid(form)
