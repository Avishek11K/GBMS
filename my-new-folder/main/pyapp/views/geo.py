from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from pyapp.services import geo


def _throttled(request, bucket, limit=40):
    ident = request.user.pk if request.user.is_authenticated else request.META.get("REMOTE_ADDR", "?")
    key = f"geo:rate:{bucket}:{ident}"
    if cache.add(key, 1, 60):
        return False
    try:
        return cache.incr(key) > limit
    except ValueError:
        return False


@require_GET
def search(request):
    if _throttled(request, "s"):
        return JsonResponse({"results": [], "error": "Too many searches. Please wait a moment."}, status=429)
    results, remote_ok = geo.search(request.GET.get("q", ""))
    return JsonResponse({"results": results, "partial": not remote_ok})


@require_GET
def reverse(request):
    if _throttled(request, "r", limit=30):
        return JsonResponse({"error": "Too many requests."}, status=429)
    try:
        lat, lng = float(request.GET.get("lat", "")), float(request.GET.get("lng", ""))
    except ValueError:
        return JsonResponse({"error": "Invalid coordinates."}, status=400)
    if not geo.valid_coords(lat, lng):
        return JsonResponse({"error": "Invalid coordinates."}, status=400)
    return JsonResponse({"result": geo.reverse(lat, lng)})
