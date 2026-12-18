"""Location helpers: place search, reverse geocoding (OpenStreetMap Nominatim) and distance maths.

* A built-in list of popular localities answers instantly (and works offline).
* Everything else goes to Nominatim through the server: cached, rate-limited and sent with a proper User-Agent
  (their usage policy), so the browser never talks to a third party directly.
"""
import hashlib
import logging
import math

import requests
from django.conf import settings
from django.core.cache import cache

log = logging.getLogger(__name__)

# (name, area, lat, lng)  -- approximate centre points
PLACES = [
    ("Thamel", "Kathmandu", 27.7154, 85.3123), ("New Baneshwor", "Kathmandu", 27.6915, 85.3420),
    ("Koteshwor", "Kathmandu", 27.6779, 85.3496), ("Boudha", "Kathmandu", 27.7215, 85.3620),
    ("Kalanki", "Kathmandu", 27.6935, 85.2815), ("Balkhu", "Kathmandu", 27.6840, 85.2970),
    ("Kirtipur", "Kathmandu", 27.6783, 85.2788), ("Maharajgunj", "Kathmandu", 27.7385, 85.3300),
    ("Chabahil", "Kathmandu", 27.7180, 85.3460), ("Gongabu", "Kathmandu", 27.7350, 85.3120),
    ("Baluwatar", "Kathmandu", 27.7270, 85.3300), ("Lazimpat", "Kathmandu", 27.7270, 85.3200),
    ("Putalisadak", "Kathmandu", 27.7040, 85.3220), ("Sinamangal", "Kathmandu", 27.6960, 85.3510),
    ("Tinkune", "Kathmandu", 27.6860, 85.3470), ("Gaushala", "Kathmandu", 27.7080, 85.3450),
    ("Swayambhu", "Kathmandu", 27.7149, 85.2904), ("Kalimati", "Kathmandu", 27.6978, 85.3010),
    ("Teku", "Kathmandu", 27.6960, 85.3050), ("Tripureshwor", "Kathmandu", 27.6945, 85.3135),
    ("Anamnagar", "Kathmandu", 27.6965, 85.3290), ("Dillibazar", "Kathmandu", 27.7050, 85.3270),
    ("Kamalpokhari", "Kathmandu", 27.7090, 85.3270), ("Jorpati", "Kathmandu", 27.7230, 85.3790),
    ("Kapan", "Kathmandu", 27.7380, 85.3690), ("Budhanilkantha", "Kathmandu", 27.7770, 85.3630),
    ("Samakhusi", "Kathmandu", 27.7320, 85.3170), ("Basundhara", "Kathmandu", 27.7440, 85.3230),
    ("Dhapasi", "Kathmandu", 27.7470, 85.3130), ("Tokha", "Kathmandu", 27.7600, 85.3300),
    ("Jawalakhel", "Lalitpur", 27.6710, 85.3150), ("Pulchowk", "Lalitpur", 27.6770, 85.3180),
    ("Kupondol", "Lalitpur", 27.6840, 85.3170), ("Satdobato", "Lalitpur", 27.6580, 85.3250),
    ("Ekantakuna", "Lalitpur", 27.6630, 85.3010), ("Imadol", "Lalitpur", 27.6540, 85.3450),
    ("Gwarko", "Lalitpur", 27.6680, 85.3330), ("Lagankhel", "Lalitpur", 27.6670, 85.3220),
    ("Patan", "Lalitpur", 27.6730, 85.3250), ("Godawari", "Lalitpur", 27.5950, 85.3750),
    ("Bhaktapur", "Bhaktapur", 27.6710, 85.4298), ("Suryabinayak", "Bhaktapur", 27.6550, 85.4200),
    ("Thimi", "Bhaktapur", 27.6810, 85.3870), ("Kausaltar", "Bhaktapur", 27.6800, 85.3600),
    ("Lakeside", "Pokhara", 28.2096, 83.9590), ("Chipledhunga", "Pokhara", 28.2150, 83.9856),
    ("Butwal", "Rupandehi", 27.7006, 83.4483), ("Bharatpur", "Chitwan", 27.6833, 84.4333),
    ("Birgunj", "Parsa", 27.0104, 84.8770), ("Biratnagar", "Morang", 26.4525, 87.2718),
    ("Dharan", "Sunsari", 26.8065, 87.2846), ("Hetauda", "Makwanpur", 27.4290, 85.0320),
    ("Janakpur", "Dhanusha", 26.7288, 85.9260), ("Nepalgunj", "Banke", 28.0500, 81.6167),
]
POPULAR = ["Koteshwor", "New Baneshwor", "Thamel", "Boudha", "Kalanki", "Jawalakhel", "Bhaktapur", "Lakeside"]
LOCAL = [{"label": f"{n}, {a}", "name": n, "lat": la, "lng": ln} for n, a, la, ln in PLACES]


def popular_places():
    by = {p["name"]: p for p in LOCAL}
    return [by[n] for n in POPULAR if n in by]


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bounding_box(lat, lng, radius_km):
    dlat = radius_km / 111.0
    dlng = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.01))
    return lat - dlat, lat + dlat, lng - dlng, lng + dlng


def valid_coords(lat, lng):
    return lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180


def _headers():
    return {"User-Agent": settings.GEO["USER_AGENT"], "Accept-Language": "en", "Accept": "application/json"}


def _remote_allowed():
    """Nominatim policy: max ~1 request / second from one application."""
    return cache.add("geo:remote-slot", 1, 1)


def search(q, limit=6):
    """Returns (results, remote_ok). results: [{label, lat, lng}]"""
    q = " ".join((q or "").split())[:100]
    if len(q) < 2:
        return [], True
    ql = q.lower()
    local = [p for p in LOCAL if ql in p["label"].lower()]
    local.sort(key=lambda p: (not p["name"].lower().startswith(ql), p["name"]))
    results = [{"label": p["label"], "lat": p["lat"], "lng": p["lng"]} for p in local[:limit]]
    remote_ok = True
    # Known localities answer instantly; only unknown / multi-word queries go to the online geocoder.
    if settings.GEO["ENABLED"] and (not results or len(q.split()) >= 2):
        key = "geo:s:" + hashlib.sha1(ql.encode()).hexdigest()
        data = cache.get(key)
        if data is None and _remote_allowed():
            try:
                r = requests.get(settings.GEO["BASE_URL"] + "/search", params={
                    "format": "jsonv2", "q": q, "limit": limit, "countrycodes": settings.GEO["COUNTRY"]},
                    headers=_headers(), timeout=settings.GEO["TIMEOUT"])
                r.raise_for_status()
                data = [{"label": d["display_name"][:140], "lat": float(d["lat"]), "lng": float(d["lon"])} for d in r.json()]
                cache.set(key, data, 24 * 3600)
            except (requests.RequestException, ValueError, KeyError) as e:
                log.warning("geocode failed: %s", e)
                remote_ok = False
                data = []
        for d in data or []:
            if all(haversine_km(d["lat"], d["lng"], x["lat"], x["lng"]) > 0.4 for x in results):
                results.append(d)
    return results[:limit], remote_ok


def reverse(lat, lng):
    """Returns {address, city, label} or None."""
    if not valid_coords(lat, lng):
        return None
    key = f"geo:r:{lat:.4f}:{lng:.4f}"
    cached = cache.get(key)
    if cached is not None:
        return cached or None
    if not settings.GEO["ENABLED"]:
        return _nearest_local(lat, lng)
    if not _remote_allowed():
        return _nearest_local(lat, lng)
    try:
        r = requests.get(settings.GEO["BASE_URL"] + "/reverse", params={
            "format": "jsonv2", "lat": lat, "lon": lng, "zoom": 17, "addressdetails": 1},
            headers=_headers(), timeout=settings.GEO["TIMEOUT"])
        r.raise_for_status()
        d = r.json()
        a = d.get("address", {})
        street = a.get("road") or a.get("neighbourhood") or a.get("suburb") or a.get("quarter") or a.get("hamlet") or ""
        area = a.get("suburb") or a.get("neighbourhood") or a.get("quarter") or a.get("village") or ""
        address = ", ".join(x for x in dict.fromkeys([street, area]) if x) or (d.get("display_name", "").split(",")[0])
        city = a.get("city") or a.get("town") or a.get("municipality") or a.get("county") or a.get("state_district") or ""
        out = {"address": address[:200], "city": city[:80], "label": d.get("display_name", "")[:160]}
        cache.set(key, out, 7 * 24 * 3600)
        return out
    except (requests.RequestException, ValueError) as e:
        log.warning("reverse geocode failed: %s", e)
        return _nearest_local(lat, lng)


def _nearest_local(lat, lng):
    best = min(LOCAL, key=lambda p: haversine_km(lat, lng, p["lat"], p["lng"]))
    if haversine_km(lat, lng, best["lat"], best["lng"]) > 8:
        return None
    area = next((a for n, a, *_ in PLACES if n == best["name"]), "")
    return {"address": f"Near {best['name']}", "city": area, "label": best["label"]}
