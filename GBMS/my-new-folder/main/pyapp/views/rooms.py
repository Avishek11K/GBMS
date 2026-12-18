from django.utils.translation import gettext
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from pyapp.forms import RoomFilterForm, RoomForm, ApplicationForm, validate_new_images
from pyapp.models import Application, Conversation, Favorite, Room, RoomImage, Tenancy
from pyapp.services import geo
from pyapp.core.permissions import is_landlord, landlord_required


def _filtered_rooms(form):
    qs = Room.objects.select_related("landlord", "landlord__profile").prefetch_related("images")
    if not form.is_valid():
        return qs
    d, cfg = form.cleaned_data, settings.GBMS
    if d.get("q"):
        q = d["q"]
        qs = qs.filter(Q(title__icontains=q) | Q(address__icontains=q) | Q(city__icontains=q) | Q(description__icontains=q))
    cat = d.get("category")
    if cat == "budget":
        qs = qs.filter(price__lte=cfg["PRICE_BUDGET_MAX"])
    elif cat == "standard":
        qs = qs.filter(price__gt=cfg["PRICE_BUDGET_MAX"], price__lte=cfg["PRICE_STANDARD_MAX"])
    elif cat == "premium":
        qs = qs.filter(price__gt=cfg["PRICE_STANDARD_MAX"])
    if d.get("min_price") is not None:
        qs = qs.filter(price__gte=d["min_price"])
    if d.get("max_price") is not None:
        qs = qs.filter(price__lte=d["max_price"])
    for f in ("status", "room_type"):
        if d.get(f):
            qs = qs.filter(**{f: d[f]})
    if d.get("preferred"):
        qs = qs.filter(preferred_tenant__in=[d["preferred"], "any"])
    for f in ("wifi", "furnished", "parking", "attached_bathroom"):
        if d.get(f):
            qs = qs.filter(**{f: True})
    if d.get("hide_fixed"):
        qs = qs.exclude(status=Room.FIXED)
    return qs.order_by({"low": "price", "high": "-price"}.get(d.get("sort"), "-created_at"))


def _room_json(r, request):
    cover = r.cover
    return {
        "id": r.pk, "title": r.title, "price": r.price, "lat": r.latitude, "lng": r.longitude,
        "status": r.status, "statusLabel": r.get_status_display(), "address": r.address,
        "url": r.get_absolute_url(), "img": cover.image.url if cover else "",
        "dist": round(r.distance_km, 1) if hasattr(r, "distance_km") else None,
    }


def _apply_near(form, qs):
    """Returns (rooms, near). With lat/lng: rooms within `radius` km, nearest first (unless sorted by price)."""
    d = form.cleaned_data if form.is_valid() else {}
    lat, lng = d.get("lat"), d.get("lng")
    if not geo.valid_coords(lat, lng):
        return qs, None
    radius = d.get("radius") or 5
    la0, la1, ln0, ln1 = geo.bounding_box(lat, lng, radius)
    rooms = []
    for r in qs.filter(latitude__range=(la0, la1), longitude__range=(ln0, ln1)):
        dist = geo.haversine_km(lat, lng, r.latitude, r.longitude)
        if dist <= radius:
            r.distance_km = dist
            rooms.append(r)
    if d.get("sort") not in ("low", "high"):
        rooms.sort(key=lambda r: r.distance_km)
    return rooms, {"lat": lat, "lng": lng, "radius": radius, "label": d.get("near") or "your location"}


def room_list(request):
    form = RoomFilterForm(request.GET)
    qs = _filtered_rooms(form)
    rooms, near = _apply_near(form, qs)
    page = Paginator(rooms, 12).get_page(request.GET.get("page"))
    located = [r for r in rooms if r.has_location] if near else qs.exclude(latitude=None).exclude(longitude=None)
    map_rooms = [_room_json(r, request) for r in list(located)[:300]]
    base = request.GET.copy()
    for k in ("page", "lat", "lng", "near"):
        base.pop(k, None)
    popular = []
    for p in geo.popular_places():
        q = base.copy()
        q.update({"lat": p["lat"], "lng": p["lng"], "near": p["name"]})
        popular.append({"name": p["name"], "href": "?" + q.urlencode(), "active": bool(near) and near["label"] == p["name"]})
    favs = set()
    if request.user.is_authenticated:
        favs = set(Favorite.objects.filter(user=request.user).values_list("room_id", flat=True))
    params = request.GET.copy()
    params.pop("page", None)
    cat_params = request.GET.copy()
    cat_params.pop("page", None)
    cat_params.pop("category", None)
    cfg = settings.GBMS
    return render(request, "rooms/list.html", {
        "form": form, "page": page, "map_rooms": map_rooms, "favs": favs, "near": near, "popular": popular,
        "clear_near": "?" + base.urlencode(),
        "radius_choices": [(v, gettext("%(n)s km") % {"n": v}) for v in (1, 2, 5, 10, 25, 50)],
        "radius_value": near["radius"] if near else 5,
        "querystring": params.urlencode(), "cat_querystring": cat_params.urlencode(),
        "total": len(rooms) if near else qs.count(), "view_mode": "map" if request.GET.get("view") == "map" else "grid",
        "budget_max": cfg["PRICE_BUDGET_MAX"], "standard_max": cfg["PRICE_STANDARD_MAX"],
        "active_category": request.GET.get("category", ""),
    })


def room_detail(request, pk):
    room = get_object_or_404(
        Room.objects.select_related("landlord", "landlord__profile").prefetch_related("images"), pk=pk)
    user = request.user
    owner = user.is_authenticated and room.landlord_id == user.pk
    if not owner:
        Room.objects.filter(pk=pk).update(views=F("views") + 1)
    ctx = {"room": room, "is_owner": owner, "images": list(room.images.all())}
    if user.is_authenticated and not owner:
        renter = not is_landlord(user)
        ctx["is_renter"] = renter
        ctx["is_fav"] = Favorite.objects.filter(user=user, room=room).exists()
        if renter:
            ctx["application"] = Application.objects.filter(room=room, seeker=user).first()
            ctx["conversation"] = Conversation.objects.filter(room=room, renter=user).first()
            ctx["is_my_room"] = Tenancy.objects.filter(room=room, tenant=user, is_active=True).exists()
            ctx["apply_form"] = ApplicationForm()
    if owner:
        ctx["applications"] = room.applications.select_related("seeker", "seeker__profile")
        ctx["conversations"] = room.conversations.select_related("renter")
        ctx["tenancy"] = room.current_tenancy
        ctx["status_choices"] = Room.STATUS_CHOICES
    ctx["similar"] = (
        Room.objects.exclude(pk=room.pk).exclude(status=Room.FIXED)
        .filter(price__gte=room.price * 0.7, price__lte=room.price * 1.3)
        .prefetch_related("images")[:3]
    )
    ctx["map_rooms"] = [_room_json(room, request)] if room.has_location else []
    return render(request, "rooms/detail.html", ctx)


@landlord_required
def my_rooms(request):
    rooms = Room.objects.filter(landlord=request.user).prefetch_related("images", "tenancies__tenant")
    status = request.GET.get("status")
    if status in dict(Room.STATUS_CHOICES):
        rooms = rooms.filter(status=status)
    counts = {s: Room.objects.filter(landlord=request.user, status=s).count() for s, _ in Room.STATUS_CHOICES}
    return render(request, "rooms/manage.html", {
        "rooms": rooms, "counts": counts, "active_status": status or "",
        "status_choices": Room.STATUS_CHOICES,
    })


def _save_room(request, instance=None):
    form = RoomForm(request.POST or None, instance=instance)
    max_img = settings.GBMS["MAX_ROOM_IMAGES"]
    existing = instance.images.count() if instance else 0
    if request.method == "POST":
        files, errors = validate_new_images(request.FILES.getlist("images"), existing, max_img)
        for e in errors:
            messages.warning(request, e)
        if form.is_valid():
            with transaction.atomic():
                room = form.save(commit=False)
                room.landlord = request.user
                room.save()
                made_cover = existing > 0
                for f in files:
                    RoomImage.objects.create(room=room, image=f, is_cover=not made_cover)
                    made_cover = True
            messages.success(request, "Room saved." if instance else "Room added. It's now visible to room seekers.")
            return None, redirect("room_detail", pk=room.pk)
        messages.error(request, gettext("Please fix the errors below."))
    return form, None


@landlord_required
def room_create(request):
    form, resp = _save_room(request)
    if resp:
        return resp
    return render(request, "rooms/form.html", {"form": form, "editing": False, "max_images": settings.GBMS["MAX_ROOM_IMAGES"]})


@landlord_required
def room_edit(request, pk):
    room = get_object_or_404(Room, pk=pk, landlord=request.user)
    form, resp = _save_room(request, room)
    if resp:
        return resp
    return render(request, "rooms/form.html", {
        "form": form, "editing": True, "room": room, "images": room.images.all(),
        "max_images": settings.GBMS["MAX_ROOM_IMAGES"],
    })


@landlord_required
def room_delete(request, pk):
    room = get_object_or_404(Room, pk=pk, landlord=request.user)
    has_tenant = room.tenancies.filter(is_active=True).exists()
    if request.method == "POST":
        if has_tenant:
            messages.error(request, gettext("This room has an active tenant. End the tenancy first."))
            return redirect("room_detail", pk=pk)
        room.delete()
        messages.success(request, gettext("Room deleted."))
        return redirect("my_rooms")
    return render(request, "rooms/delete.html", {"room": room, "has_tenant": has_tenant})


@landlord_required
@require_POST
def room_status(request, pk):
    room = get_object_or_404(Room, pk=pk, landlord=request.user)
    new = request.POST.get("status")
    if new not in dict(Room.STATUS_CHOICES):
        messages.error(request, gettext("Invalid status."))
    elif new == Room.AVAILABLE and room.tenancies.filter(is_active=True).exists():
        messages.error(request, gettext("This room has an active tenant. End the tenancy before marking it available."))
    else:
        room.status = new
        room.save(update_fields=["status", "updated_at"])
        messages.success(request, gettext("“%(title)s” is now %(v1)s.") % {"title": room.title, "v1": room.get_status_display()})
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "my_rooms")


@landlord_required
@require_POST
def image_delete(request, pk, img_pk):
    img = get_object_or_404(RoomImage, pk=img_pk, room__pk=pk, room__landlord=request.user)
    was_cover, room = img.is_cover, img.room
    img.delete()
    if was_cover:
        nxt = room.images.first()
        if nxt:
            nxt.is_cover = True
            nxt.save(update_fields=["is_cover"])
    return redirect("room_edit", pk=pk)


@landlord_required
@require_POST
def image_cover(request, pk, img_pk):
    img = get_object_or_404(RoomImage, pk=img_pk, room__pk=pk, room__landlord=request.user)
    with transaction.atomic():
        RoomImage.objects.filter(room=img.room).update(is_cover=False)
        img.is_cover = True
        img.save(update_fields=["is_cover"])
    return redirect("room_edit", pk=pk)


@login_required
@require_POST
def favorite_toggle(request, pk):
    room = get_object_or_404(Room, pk=pk)
    fav, created = Favorite.objects.get_or_create(user=request.user, room=room)
    if not created:
        fav.delete()
    if request.headers.get("x-requested-with") == "fetch":
        return JsonResponse({"saved": created})
    nxt = request.POST.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect("room_detail", pk=pk)


@login_required
def saved_rooms(request):
    items = list(Favorite.objects.filter(user=request.user).select_related("room").prefetch_related("room__images"))
    return render(request, "rooms/saved.html", {"items": items, "favs": {f.room_id for f in items}})
