from datetime import date, timedelta
from unittest import mock

import requests
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from pyapp.models import Bill, BillItem, OnlinePayment, Payment, Room, Tenancy
from pyapp.services import geo
from pyapp.tests.test_flows import PW, mkuser
from pyapp.tests.test_payments import PAY

GEO = {"ENABLED": True, "BASE_URL": "https://nominatim.example", "COUNTRY": "np", "USER_AGENT": "GBMS-test", "TIMEOUT": 3}


def fake(status=200, data=None):
    m = mock.Mock(status_code=status)
    m.json.return_value = data
    m.raise_for_status.return_value = None
    return m


@override_settings(GEO=GEO)
class GeoTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_distance_and_box(self):
        d = geo.haversine_km(27.6779, 85.3496, 27.6915, 85.3420)  # Koteshwor -> Baneshwor
        self.assertTrue(1.2 < d < 2.2)
        la0, la1, ln0, ln1 = geo.bounding_box(27.7, 85.3, 5)
        self.assertTrue(la0 < 27.7 < la1 and ln0 < 85.3 < ln1)

    @mock.patch("pyapp.services.geo.requests.get")
    def test_local_places_need_no_network(self, get):
        r = self.client.get(reverse("geo_search"), {"q": "kotesh"})
        self.assertEqual(r.json()["results"][0]["label"], "Koteshwor, Kathmandu")
        get.assert_not_called()

    @mock.patch("pyapp.services.geo.requests.get")
    def test_remote_search_cached_and_deduped(self, get):
        get.return_value = fake(200, [{"display_name": "Tinau Chowk, Butwal, Lumbini, Nepal", "lat": "27.70", "lon": "83.45"}])
        for _ in range(2):
            r = self.client.get(reverse("geo_search"), {"q": "tinau chowk"})
        self.assertEqual(r.json()["results"][0]["lat"], 27.70)
        self.assertEqual(get.call_count, 1)  # second call served from cache
        self.assertEqual(get.call_args[1]["headers"]["User-Agent"], "GBMS-test")
        self.assertEqual(get.call_args[1]["params"]["countrycodes"], "np")

    @mock.patch("pyapp.services.geo.requests.get", side_effect=requests.ConnectionError("down"))
    def test_search_survives_outage(self, get):
        r = self.client.get(reverse("geo_search"), {"q": "unknown place xyz"})
        self.assertEqual((r.status_code, r.json()["results"], r.json()["partial"]), (200, [], True))

    @mock.patch("pyapp.services.geo.requests.get")
    def test_reverse_geocode_and_fallback(self, get):
        get.return_value = fake(200, {"display_name": "Gaushala, Kathmandu, Nepal", "address": {"road": "Ring Road", "suburb": "Gaushala", "city": "Kathmandu"}})
        j = self.client.get(reverse("geo_reverse"), {"lat": 27.7081, "lng": 85.3452}).json()["result"]
        self.assertEqual((j["address"], j["city"]), ("Ring Road, Gaushala", "Kathmandu"))
        cache.clear()
        get.side_effect = requests.ConnectionError("down")
        j = self.client.get(reverse("geo_reverse"), {"lat": 27.6780, "lng": 85.3497}).json()["result"]
        self.assertEqual(j["address"], "Near Koteshwor")

    def test_validation_and_rate_limit(self):
        for bad in ({"lat": "x", "lng": "1"}, {"lat": 200, "lng": 1}, {}):
            self.assertEqual(self.client.get(reverse("geo_reverse"), bad).status_code, 400)
        self.assertEqual(self.client.post(reverse("geo_search")).status_code, 405)
        codes = {self.client.get(reverse("geo_search"), {"q": "kot"}).status_code for _ in range(45)}
        self.assertIn(429, codes)


class NearbyTests(TestCase):
    def setUp(self):
        cache.clear(); cache.set("gbms:billing_tick", 1, 3600)
        self.ll = mkuser("ll@x.com", "landlord")
        self.sk = mkuser("sk@x.com", "roomseeker")
        mk = lambda t, la, ln, p=5000: Room.objects.create(landlord=self.ll, title=t, description="d", price=p, address="a", latitude=la, longitude=ln)
        self.near, self.mid, self.far = mk("Near", 27.6781, 85.3497), mk("Mid", 27.6915, 85.3420, 9000), mk("Far", 28.2096, 83.9590)
        Room.objects.create(landlord=self.ll, title="NoPin", description="d", price=1, address="a")

    def test_sorted_by_distance_within_radius(self):
        r = self.client.get(reverse("room_list"), {"lat": 27.6779, "lng": 85.3496, "radius": 5, "near": "Koteshwor"})
        titles = [x.title for x in r.context["page"].object_list]
        self.assertEqual(titles, ["Near", "Mid"])
        self.assertLess(r.context["page"].object_list[0].distance_km, 0.1)
        self.assertEqual(r.context["near"]["label"], "Koteshwor")
        r = self.client.get(reverse("room_list"), {"lat": 27.6779, "lng": 85.3496, "radius": 1})
        self.assertEqual([x.title for x in r.context["page"].object_list], ["Near"])

    def test_near_combines_with_filters_and_map(self):
        r = self.client.get(reverse("room_list"), {"lat": 27.6779, "lng": 85.3496, "radius": 25, "max_price": 6000, "view": "map"})
        self.assertEqual([x.title for x in r.context["page"].object_list], ["Near"])
        self.assertEqual(len(r.context["map_rooms"]), 1)
        self.assertEqual(r.context["map_rooms"][0]["dist"], round(r.context["page"].object_list[0].distance_km, 1))
        r = self.client.get(reverse("room_list"), {"lat": 27.6779, "lng": 85.3496, "radius": 50, "sort": "high"})
        self.assertEqual([x.title for x in r.context["page"].object_list], ["Mid", "Near"])  # price sort wins

    def test_bad_coordinates_ignored(self):
        r = self.client.get(reverse("room_list"), {"lat": "abc", "lng": "999"})
        self.assertEqual(r.status_code, 200); self.assertIsNone(r.context["near"])

    def test_room_requires_a_pin_and_popular_chips(self):
        self.client.login(username="ll@x.com", password=PW)
        r = self.client.post(reverse("room_create"), {"title": "X", "description": "d", "room_type": "room", "price": 5, "deposit": 0, "address": "a",
                                                     "bedrooms": 1, "bathrooms": 1, "preferred_tenant": "any", "status": "available"})
        self.assertIn("Drop a pin", r.content.decode())
        self.client.login(username="sk@x.com", password=PW)
        self.assertTrue(self.client.get(reverse("room_list")).context["popular"])


@override_settings(PAYMENTS={**PAY, "SIMULATOR": True})
class SimulatorTests(TestCase):
    def setUp(self):
        cache.clear(); cache.set("gbms:billing_tick", 1, 3600)
        self.ll, self.t1, self.t2 = mkuser("ll@x.com", "landlord"), mkuser("t1@x.com", "tenant"), mkuser("t2@x.com", "tenant")
        room = Room.objects.create(landlord=self.ll, title="R", description="d", price=5000, address="a")
        ten = Tenancy.objects.create(room=room, tenant=self.t1, monthly_rent=5000, start_date=date.today() - timedelta(days=40), electricity_mode="included")
        self.bill = Bill.objects.create(tenancy=ten, month=date.today().replace(day=1), due_date=date.today())
        BillItem.objects.create(bill=self.bill, label="Rent", amount=5000, kind="rent"); self.bill.recalc()

    def start(self, amount=2000):
        self.client.login(username="t1@x.com", password=PW)
        return self.client.post(reverse("pay_start", args=[self.bill.pk]), {"gateway": "demo", "amount": amount})

    def test_pay_fail_cancel(self):
        r = self.start(); op = OnlinePayment.objects.get()
        self.assertRedirects(r, reverse("demo_gateway", args=[op.ref]))
        self.assertIn("TEST MODE", self.client.get(reverse("demo_gateway", args=[op.ref])).content.decode())
        self.client.post(reverse("demo_gateway", args=[op.ref]), {"action": "pay"})
        op.refresh_from_db(); self.bill.refresh_from_db()
        self.assertEqual((op.status, self.bill.paid_amount, Payment.objects.get().method), ("success", 2000, "demo"))
        self.client.post(reverse("demo_gateway", args=[op.ref]), {"action": "pay"})  # replay
        self.assertEqual(Payment.objects.count(), 1)
        for action, expect in (("fail", "failed"), ("cancel", "canceled")):
            self.start(100); o = OnlinePayment.objects.filter(status="initiated").get()
            self.client.post(reverse("demo_gateway", args=[o.ref]), {"action": action})
            o.refresh_from_db(); self.assertEqual(o.status, expect)
        self.assertEqual(Payment.objects.count(), 1)

    def test_only_payer_and_only_when_enabled(self):
        self.start(); op = OnlinePayment.objects.get()
        self.client.login(username="t2@x.com", password=PW)
        self.assertEqual(self.client.post(reverse("demo_gateway", args=[op.ref]), {"action": "pay"}).status_code, 404)
        self.client.login(username="ll@x.com", password=PW)
        self.assertEqual(self.client.get(reverse("demo_gateway", args=[op.ref])).status_code, 404)
        with override_settings(PAYMENTS={**PAY, "SIMULATOR": False}):
            self.client.login(username="t1@x.com", password=PW)
            self.assertEqual(self.client.get(reverse("demo_gateway", args=[op.ref])).status_code, 404)
            self.client.post(reverse("pay_start", args=[self.bill.pk]), {"gateway": "demo", "amount": 100})
            self.assertEqual(OnlinePayment.objects.count(), 1)
