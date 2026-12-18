from django.utils.translation import gettext
from pyapp.core.i18n import T
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from pyapp.forms import ApplicationForm
from pyapp.models import Application, Conversation, Room
from pyapp.services.notifications import notify
from pyapp.core.permissions import landlord_required, renter_required


@renter_required
@require_POST
def apply(request, pk):
    room = get_object_or_404(Room, pk=pk)
    if not room.can_receive_requests:
        messages.error(request, gettext("This room is already fixed with a tenant. Applications are closed."))
        return redirect("room_detail", pk=pk)
    if Application.objects.filter(room=room, seeker=request.user).exists():
        messages.info(request, gettext("You have already applied to this room."))
        return redirect("room_detail", pk=pk)
    form = ApplicationForm(request.POST)
    if not form.is_valid():
        messages.error(request, gettext("Could not send application:") + " " + "; ".join(sum(form.errors.values(), [])))
        return redirect("room_detail", pk=pk)
    app = form.save(commit=False)
    app.room, app.seeker = room, request.user
    app.save()
    Conversation.objects.get_or_create(room=room, renter=request.user, defaults={"landlord": room.landlord})
    name = request.user.get_full_name() or request.user.username
    notify(room.landlord, "application", T("New application: %(title)s", title=room.title), T("%(name)s applied for your room.", name=name), "/manage/applications/")
    messages.success(request, gettext("Application sent! You can chat with the landlord right here in GBMS."))
    return redirect("room_detail", pk=pk)


@renter_required
def my_applications(request):
    apps = Application.objects.filter(seeker=request.user).select_related("room", "room__landlord").prefetch_related("room__images")
    return render(request, "applications/mine.html", {"applications": apps})


@renter_required
@require_POST
def application_delete(request, pk):
    app = get_object_or_404(Application, pk=pk, seeker=request.user)
    room = app.room
    notify(room.landlord, "application", T("Application withdrawn: %(title)s", title=room.title),
           T("%(v0)s removed their application.", v0=request.user.get_full_name() or request.user.username), "/manage/applications/", email=False)
    app.delete()
    messages.success(request, gettext("Application deleted."))
    return redirect("my_applications")


@landlord_required
def landlord_applications(request):
    status = request.GET.get("status", "")
    apps = (Application.objects.filter(room__landlord=request.user)
            .select_related("room", "seeker", "seeker__profile"))
    if status in dict(Application.STATUS_CHOICES):
        apps = apps.filter(status=status)
    from pyapp.models import TenancyRequest
    reqs = TenancyRequest.objects.filter(room__landlord=request.user, status="pending").select_related("room", "user", "user__profile")
    return render(request, "applications/landlord.html", {"applications": apps, "requests": reqs, "status": status})


@landlord_required
@require_POST
def application_action(request, pk, action):
    app = get_object_or_404(Application, pk=pk, room__landlord=request.user)
    room = app.room
    if action == "accept":
        if room.status == Room.FIXED:
            messages.error(request, gettext("This room is already fixed. Mark it Available first if you want to accept someone else."))
            return redirect("landlord_applications")
        app.status = Application.ACCEPTED
        app.save(update_fields=["status", "updated_at"])
        room.status = Room.BOOKED
        room.save(update_fields=["status", "updated_at"])
        notify(app.seeker, "application", T("Application accepted: %(title)s", title=room.title),
               T("The landlord accepted your application. The room is marked Booked for you."), "/applications/")
        messages.success(request, gettext("Accepted. Room marked Booked. Add them as a tenant when they move in."))
    elif action == "decline":
        app.status = Application.DECLINED
        app.save(update_fields=["status", "updated_at"])
        notify(app.seeker, "application", T("Application update: %(title)s", title=room.title),
               T("The landlord declined your application. Keep exploring other rooms!"), "/applications/")
        messages.info(request, gettext("Application declined."))
    else:
        messages.error(request, gettext("Unknown action."))
    return redirect("landlord_applications")
