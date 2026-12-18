from django.utils.translation import gettext
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from pyapp.models import Conversation, Room, Tenancy
from pyapp.core.permissions import conversation_open_for, is_landlord, landlord_required, renter_required


@login_required
def inbox(request):
    u = request.user
    convs = (Conversation.objects.filter(Q(renter=u) | Q(landlord=u))
             .select_related("room", "renter", "landlord", "renter__profile", "landlord__profile")
             .annotate(unread=Count("messages", filter=Q(messages__read_at__isnull=True) & ~Q(messages__sender=u))))
    items = []
    for c in convs:
        last = c.messages.order_by("-created_at").first()
        items.append({"conv": c, "other": c.other(u), "last": last, "unread": c.unread})
    return render(request, "chat/inbox.html", {"items": items})


@login_required
def thread(request, pk):
    conv = get_object_or_404(Conversation.objects.select_related("room", "renter", "landlord", "renter__profile", "landlord__profile"), pk=pk)
    if not conv.includes(request.user):
        raise PermissionDenied
    conv.messages.filter(read_at__isnull=True).exclude(sender=request.user).update(read_at=timezone.now())
    msgs = list(conv.messages.select_related("sender").order_by("-created_at")[:200])[::-1]
    other = conv.other(request.user)
    return render(request, "chat/thread.html", {
        "conv": conv, "messages_list": msgs, "other": other,
        "can_send": conversation_open_for(request.user, conv),
    })


@renter_required
def start_with_landlord(request, room_pk):
    room = get_object_or_404(Room, pk=room_pk)
    conv = Conversation.objects.filter(room=room, renter=request.user).first()
    if conv is None:
        is_my_room = Tenancy.objects.filter(room=room, tenant=request.user, is_active=True).exists()
        if not room.can_receive_requests and not is_my_room:
            messages.error(request, gettext("This room is fixed with a tenant, so messaging is closed."))
            return redirect("room_detail", pk=room.pk)
        conv = Conversation.objects.create(room=room, renter=request.user, landlord=room.landlord)
    return redirect("chat_thread", pk=conv.pk)


@landlord_required
def start_with_renter(request, room_pk, user_pk):
    room = get_object_or_404(Room, pk=room_pk, landlord=request.user)
    renter = get_object_or_404(User, pk=user_pk)
    if is_landlord(renter):
        raise PermissionDenied
    conv, _ = Conversation.objects.get_or_create(room=room, renter=renter, defaults={"landlord": request.user})
    return redirect("chat_thread", pk=conv.pk)
