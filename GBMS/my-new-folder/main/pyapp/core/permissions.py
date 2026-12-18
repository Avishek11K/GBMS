from django.utils.translation import gettext
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from pyapp.models import Profile, Room, Tenancy


def get_profile(user):
    """Return the user's Profile, creating a sane default (e.g. for admin-made users)."""
    try:
        return user.profile
    except Profile.DoesNotExist:
        return Profile.objects.create(user=user, role=Profile.ROOMSEEKER)


def is_landlord(user):
    return user.is_authenticated and get_profile(user).role == Profile.LANDLORD


def active_tenancy(user):
    if not user.is_authenticated:
        return None
    return (
        Tenancy.objects.filter(tenant=user, is_active=True)
        .select_related("room", "room__landlord", "room__landlord__profile")
        .first()
    )


def landlord_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if not is_landlord(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def renter_required(view):
    """Room seekers and tenants (everyone who is not a landlord)."""

    @wraps(view)
    @login_required
    def wrapper(request, *args, **kwargs):
        if is_landlord(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)

    return wrapper


def tenancy_required(view):
    """Renter who currently lives in a room managed through GBMS."""

    @wraps(view)
    @renter_required
    def wrapper(request, *args, **kwargs):
        tenancy = active_tenancy(request.user)
        if tenancy is None:
            messages.info(request, gettext("Link your current room first to use this feature."))
            return redirect("join_room")
        request.tenancy = tenancy
        return view(request, *args, **kwargs)

    return wrapper


def conversation_open_for(user, conv):
    """May `user` still send messages in `conv`?

    Landlords always can. Renters can unless the room is FIXED for somebody else.
    """
    if user.pk == conv.landlord_id:
        return True
    if conv.room.status != Room.FIXED:
        return True
    return Tenancy.objects.filter(room=conv.room, tenant=user, is_active=True).exists()
