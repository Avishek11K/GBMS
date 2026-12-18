from django.utils.translation import gettext
from pyapp.core.i18n import T
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from pyapp.forms import ComplaintForm, ReplyForm, StatusForm
from pyapp.models import QUICK_PROBLEMS, Complaint, ComplaintMessage
from pyapp.services.notifications import notify
from pyapp.core.permissions import is_landlord, tenancy_required


def _complaint_for(user, pk):
    c = get_object_or_404(Complaint.objects.select_related("tenancy", "tenancy__room", "tenancy__room__landlord", "tenancy__tenant"), pk=pk)
    as_landlord = c.tenancy.room.landlord_id == user.pk
    if not (as_landlord or c.tenancy.tenant_id == user.pk):
        raise PermissionDenied
    return c, as_landlord


@login_required
def complaint_list(request):
    u, landlord = request.user, is_landlord(request.user)
    qs = Complaint.objects.select_related("tenancy", "tenancy__room", "tenancy__tenant")
    qs = qs.filter(tenancy__room__landlord=u) if landlord else qs.filter(tenancy__tenant=u)
    status = request.GET.get("status", "")
    if status in dict(Complaint.STATUS_CHOICES):
        qs = qs.filter(status=status)
    return render(request, "complaints/list.html", {"complaints": qs, "status": status, "is_landlord_view": landlord})


@tenancy_required
@require_POST
def complaint_create(request):
    data = request.POST.copy()
    preset = {k: d for k, _l, _i, d in QUICK_PROBLEMS}
    if not data.get("description", "").strip():
        data["description"] = preset.get(data.get("category"), "") or gettext("Please check this problem.")
    form = ComplaintForm(data, request.FILES)
    if not form.is_valid():
        messages.error(request, gettext("Could not send:") + " " + "; ".join(sum(form.errors.values(), [])))
        return redirect(request.POST.get("back") if request.POST.get("back", "").startswith("/") and not request.POST.get("back", "").startswith("//") else "dashboard")
    c = form.save(commit=False)
    c.tenancy = request.tenancy
    c.save()
    who = request.user.get_full_name() or request.user.username
    notify(c.landlord, "complaint", f"{'URGENT: ' if c.urgent else ''}{c.title}: {c.room.title}",
           f"{who}: {c.description[:120]}", reverse("complaint_detail", args=[c.pk]))
    messages.success(request, gettext("Your landlord has been notified right away."))
    return redirect("complaint_detail", pk=c.pk)


@login_required
def complaint_detail(request, pk):
    c, as_landlord = _complaint_for(request.user, pk)
    return render(request, "complaints/detail.html", {
        "c": c, "as_landlord": as_landlord, "thread": c.thread.select_related("author"),
        "reply_form": ReplyForm(), "status_choices": Complaint.STATUS_CHOICES,
    })


@login_required
@require_POST
def complaint_reply(request, pk):
    c, as_landlord = _complaint_for(request.user, pk)
    form = ReplyForm(request.POST)
    if form.is_valid():
        ComplaintMessage.objects.create(complaint=c, author=request.user, body=form.cleaned_data["body"])
        if as_landlord and c.status == Complaint.OPEN:
            c.status = Complaint.IN_PROGRESS
            c.save(update_fields=["status"])
        elif not as_landlord and c.status == Complaint.RESOLVED:
            c.status, c.resolved_at = Complaint.OPEN, None
            c.save(update_fields=["status", "resolved_at"])
        other = c.tenant if as_landlord else c.landlord
        notify(other, "complaint", T("New reply: %(title)s", title=c.title), form.cleaned_data["body"][:120],
               reverse("complaint_detail", args=[c.pk]), email=False)
    return redirect("complaint_detail", pk=pk)


@login_required
@require_POST
def complaint_status(request, pk):
    c, as_landlord = _complaint_for(request.user, pk)
    if not as_landlord:
        raise PermissionDenied
    form = StatusForm(request.POST)
    if form.is_valid():
        c.status = form.cleaned_data["status"]
        c.resolved_at = timezone.now() if c.status == Complaint.RESOLVED else None
        c.save(update_fields=["status", "resolved_at"])
        notify(c.tenant, "complaint", f"{c.title}: {c.get_status_display()}",
               T("Your landlord updated the status to %(v0)s.", v0=c.get_status_display()), reverse("complaint_detail", args=[c.pk]))
        messages.success(request, gettext("Status updated and tenant notified."))
    return redirect("complaint_detail", pk=pk)
