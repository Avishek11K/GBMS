import io
from datetime import date, timedelta

from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from PIL import Image

from pyapp.services.billing import run_billing_cycle
from pyapp.models import (Application, Bill, Complaint, Conversation, Message, Notification, Profile, Room, Tenancy,
                          TenancyRequest)
from pyapp.realtime.routing import websocket_urlpatterns

PW = "Str0ng!Pass-77"


def mkuser(email, role, name="Test User"):
    u = User.objects.create_user(username=email, email=email, password=PW, first_name=name.split()[0], last_name=name.split()[-1])
    Profile.objects.create(user=u, role=role, phone="9800000000")
    return u


def img(name="a.png"):
    b = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(b, "PNG")
    return SimpleUploadedFile(name, b.getvalue(), content_type="image/png")


class Base(TestCase):
    def setUp(self):
        cache.clear()
        cache.set("gbms:billing_tick", 1, 3600)  # keep the lazy billing tick out of the way
        self.ll = mkuser("ll@x.com", "landlord", "Ram Landlord")
        self.ll2 = mkuser("ll2@x.com", "landlord", "Other Landlord")
        self.sk = mkuser("sk@x.com", "roomseeker", "Sita Seeker")
        self.sk2 = mkuser("sk2@x.com", "roomseeker", "Hari Seeker")
        self.room = Room.objects.create(landlord=self.ll, title="Room A", description="d", price=5000, address="Ktm",
                                        latitude=27.7, longitude=85.3)

    def login(self, u):
        self.client.logout()
        assert self.client.login(username=u.email, password=PW)


class AuthTests(Base):
    def test_register_login_and_roles(self):
        r = self.client.post(reverse("register"), {
            "full_name": "New Person", "email": "New@Example.com", "phone": "98-1234 5678", "role": "landlord",
            "password1": PW, "password2": PW})
        self.assertRedirects(r, reverse("profile"))
        u = User.objects.get(username="new@example.com")
        self.assertEqual(u.profile.role, "landlord")
        self.assertEqual(u.profile.phone, "9812345678")
        self.client.logout()
        r = self.client.post(reverse("login"), {"identifier": "NEW@example.com", "password": PW})
        self.assertRedirects(r, reverse("dashboard"))

    def test_weak_password_and_duplicate(self):
        r = self.client.post(reverse("register"), {"full_name": "A B", "email": "ll@x.com", "phone": "9800000000",
                                                   "role": "roomseeker", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "already exists")
        self.assertContains(r, "too common")

    def test_login_lockout(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"identifier": "ll@x.com", "password": "wrong"})
        r = self.client.post(reverse("login"), {"identifier": "ll@x.com", "password": PW})
        self.assertContains(r, "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_open_redirect_blocked(self):
        r = self.client.post(reverse("login"), {"identifier": "ll@x.com", "password": PW, "next": "https://evil.com/"})
        self.assertRedirects(r, reverse("dashboard"))

    def test_logout_requires_post(self):
        self.login(self.ll)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("landing"))

    def test_security_headers(self):
        r = self.client.get(reverse("landing"))
        self.assertIn("Content-Security-Policy", r)
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.login(self.ll)
        self.assertIn("no-store", self.client.get(reverse("dashboard"))["Cache-Control"])


class PermissionTests(Base):
    def test_role_walls(self):
        self.login(self.sk)
        for name in ("my_rooms", "room_create", "tenants_list", "landlord_applications", "tenant_add"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)
        self.login(self.ll)
        for name in ("my_applications", "saved_rooms_x"):
            if name == "my_applications":
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_anonymous_redirected(self):
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        self.assertEqual(self.client.get(reverse("room_create")).status_code, 302)
        self.assertEqual(self.client.get(reverse("room_list")).status_code, 200)

    def test_cannot_touch_other_landlords_room(self):
        self.login(self.ll2)
        self.assertEqual(self.client.get(reverse("room_edit", args=[self.room.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("room_delete", args=[self.room.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("room_status", args=[self.room.pk]), {"status": "fixed"}).status_code, 404)
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())


class RoomTests(Base):
    def test_create_with_images_and_validation(self):
        self.login(self.ll)
        bad = SimpleUploadedFile("evil.png", b"<script>alert(1)</script>", content_type="image/png")
        r = self.client.post(reverse("room_create"), {
            "title": "New Room", "description": "Nice", "room_type": "room", "price": 7000, "deposit": 0, "address": "Baneshwor",
            "bedrooms": 1, "bathrooms": 1, "preferred_tenant": "any", "status": "available", "latitude": "27.69", "longitude": "85.34",
            "images": [img("1.png"), bad]})
        room = Room.objects.get(title="New Room")
        self.assertRedirects(r, reverse("room_detail", args=[room.pk]))
        self.assertEqual(room.images.count(), 1)
        self.assertTrue(room.images.first().is_cover)
        self.assertEqual(room.price_category, "standard")

    def test_half_coordinates_rejected(self):
        self.login(self.ll)
        r = self.client.post(reverse("room_create"), {"title": "X", "description": "d", "room_type": "room", "price": 1, "deposit": 0,
                             "address": "a", "bedrooms": 1, "bathrooms": 1, "preferred_tenant": "any", "status": "available", "latitude": "27.1"})
        self.assertIn("Drop a pin", r.content.decode())

    def test_browse_filters_and_map(self):
        Room.objects.create(landlord=self.ll, title="Posh", description="d", price=30000, address="Lalitpur")
        r = self.client.get(reverse("room_list"), {"category": "premium"})
        self.assertContains(r, "Posh"); self.assertNotContains(r, "Room A")
        r = self.client.get(reverse("room_list"), {"max_price": 6000, "view": "map"})
        self.assertContains(r, "Room A"); self.assertContains(r, 'id="map"')
        self.assertEqual(self.client.get(reverse("room_list"), {"min_price": "abc"}).status_code, 200)

    def test_delete_blocked_with_active_tenant(self):
        Tenancy.objects.create(room=self.room, tenant=self.sk, monthly_rent=5000)
        self.login(self.ll)
        self.client.post(reverse("room_delete", args=[self.room.pk]))
        self.assertTrue(Room.objects.filter(pk=self.room.pk).exists())


class ApplyAndFixedTests(Base):
    def test_apply_delete_flow(self):
        self.login(self.sk)
        r = self.client.post(reverse("apply", args=[self.room.pk]), {"message": "hi", "move_in_date": ""})
        self.assertEqual(Application.objects.count(), 1)
        self.assertTrue(Conversation.objects.filter(room=self.room, renter=self.sk).exists())
        self.assertTrue(Notification.objects.filter(user=self.ll, kind="application").exists())
        self.client.post(reverse("apply", args=[self.room.pk]), {"message": "again"})
        self.assertEqual(Application.objects.count(), 1)
        app = Application.objects.get()
        self.login(self.sk2)
        self.assertEqual(self.client.post(reverse("application_delete", args=[app.pk])).status_code, 404)
        self.login(self.sk)
        self.client.post(reverse("application_delete", args=[app.pk]))
        self.assertEqual(Application.objects.count(), 0)

    def test_accept_books_and_fixed_blocks_others(self):
        self.login(self.sk)
        self.client.post(reverse("apply", args=[self.room.pk]), {"message": "hi"})
        app = Application.objects.get()
        self.login(self.ll)
        self.client.post(reverse("application_action", args=[app.pk, "accept"]))
        self.room.refresh_from_db(); self.assertEqual(self.room.status, "booked")
        self.client.post(reverse("tenant_add") + f"?room={self.room.pk}", {
            "room": self.room.pk, "tenant_email": "sk@x.com", "start_date": date.today().isoformat(), "monthly_rent": 5000,
            "security_deposit": 0, "due_day": 1, "electricity_mode": "metered", "electricity_rate": "10",
            "electricity_fixed": 0, "last_meter_reading": 100, "internet_fee": 500, "water_fee": 0})
        self.room.refresh_from_db(); self.assertEqual(self.room.status, "fixed")
        self.login(self.sk2)
        self.client.post(reverse("apply", args=[self.room.pk]), {"message": "me too"})
        self.assertFalse(Application.objects.filter(seeker=self.sk2).exists())
        r = self.client.get(reverse("chat_start", args=[self.room.pk]))
        self.assertRedirects(r, reverse("room_detail", args=[self.room.pk]))
        self.assertContains(self.client.get(reverse("room_detail", args=[self.room.pk])), "fixed with a tenant")

    def test_cannot_mark_available_with_tenant(self):
        Tenancy.objects.create(room=self.room, tenant=self.sk, monthly_rent=5000)
        Room.objects.filter(pk=self.room.pk).update(status="fixed")
        self.login(self.ll)
        self.client.post(reverse("room_status", args=[self.room.pk]), {"status": "available"})
        self.room.refresh_from_db(); self.assertEqual(self.room.status, "fixed")

    def test_landlord_cannot_apply(self):
        self.login(self.ll2)
        self.assertEqual(self.client.post(reverse("apply", args=[self.room.pk])).status_code, 403)


class TenancyBillingTests(Base):
    def make_tenancy(self, **kw):
        defaults = dict(room=self.room, tenant=self.sk, monthly_rent=5000, internet_fee=500, water_fee=200, due_day=1,
                        electricity_mode="metered", electricity_rate=10, last_meter_reading=100,
                        start_date=date.today() - timedelta(days=40))
        defaults.update(kw)
        return Tenancy.objects.create(**defaults)

    def test_cycle_creates_bill_notifies_and_is_idempotent(self):
        t = self.make_tenancy()
        stats = run_billing_cycle(date.today().replace(day=1) + timedelta(days=2))
        self.assertGreaterEqual(stats["created"], 1)
        bill = t.bills.latest("month")
        self.assertEqual(bill.total, 5700)  # rent + internet + water
        self.assertTrue(bill.needs_reading)
        self.assertTrue(Notification.objects.filter(user=self.sk, kind="bill").exists())
        self.assertTrue(Notification.objects.filter(user=self.ll, title__startswith="Enter meter").exists())
        n = Bill.objects.count()
        run_billing_cycle(date.today().replace(day=1) + timedelta(days=2))
        self.assertEqual(Bill.objects.count(), n)

    def test_meter_reading_and_payments(self):
        t = self.make_tenancy()
        run_billing_cycle(date.today().replace(day=1) + timedelta(days=2))
        bill = t.bills.latest("month")
        self.login(self.ll)
        self.client.post(reverse("bill_reading", args=[bill.pk]), {"curr_reading": 150})
        bill.refresh_from_db()
        self.assertEqual(bill.total, 5700 + 500); self.assertFalse(bill.needs_reading)
        t.refresh_from_db(); self.assertEqual(t.last_meter_reading, 150)
        self.client.post(reverse("bill_reading", args=[bill.pk]), {"curr_reading": 10})  # lower than previous
        bill.refresh_from_db(); self.assertEqual(bill.total, 6200)
        self.client.post(reverse("bill_payment", args=[bill.pk]), {"amount": 2000, "method": "cash", "paid_on": date.today().isoformat(), "note": ""})
        bill.refresh_from_db(); self.assertEqual((bill.status, bill.balance), ("partial", 4200))
        self.client.post(reverse("bill_payment", args=[bill.pk]), {"amount": 999999, "method": "cash", "paid_on": date.today().isoformat()})
        bill.refresh_from_db(); self.assertEqual(bill.paid_amount, 2000)
        self.client.post(reverse("bill_payment", args=[bill.pk]), {"amount": 4200, "method": "bank", "paid_on": date.today().isoformat()})
        bill.refresh_from_db(); self.assertEqual(bill.status, "paid")

    def test_overdue_reminders_once_a_day(self):
        self.make_tenancy(electricity_mode="included")
        base = date.today().replace(day=1)
        run_billing_cycle(base + timedelta(days=1))
        count = lambda: Notification.objects.filter(user=self.sk, title__startswith="Overdue").count()
        before, day = count(), base + timedelta(days=5)
        run_billing_cycle(day)
        after_first = count()
        run_billing_cycle(day)  # same day again: nothing new
        self.assertEqual(count(), after_first)
        overdue_bills = Bill.objects.filter(due_date__lt=day).exclude(status="paid").count()
        self.assertEqual(after_first - before, overdue_bills)  # exactly one reminder per overdue bill

    def test_bill_access_control(self):
        t = self.make_tenancy()
        bill = Bill.objects.create(tenancy=t, month=date.today().replace(day=1), due_date=date.today())
        for u in (self.sk2, self.ll2):
            self.login(u)
            self.assertEqual(self.client.get(reverse("bill_detail", args=[bill.pk])).status_code, 403)
        self.login(self.sk); self.assertEqual(self.client.get(reverse("bill_detail", args=[bill.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("bill_payment", args=[bill.pk]), {"amount": 1}).status_code, 403)

    def test_join_request_flow(self):
        self.login(self.sk)
        self.client.post(reverse("join_room"), {"code": self.room.code.lower(), "message": "I live here"})
        req = TenancyRequest.objects.get()
        self.login(self.ll)
        r = self.client.post(reverse("join_request_action", args=[req.pk, "approve"]))
        self.assertIn(f"room={self.room.pk}", r["Location"])

    def test_charges_flow_into_bill(self):
        t = self.make_tenancy(electricity_mode="fixed", electricity_fixed=800)
        self.login(self.ll)
        self.client.post(reverse("charge_add", args=[t.pk]), {"name": "Garbage", "amount": 150})
        self.client.post(reverse("generate_bill", args=[t.pk]), {"month": date.today().strftime("%Y-%m")})
        bill = t.bills.get()
        self.assertEqual(bill.total, 5000 + 500 + 200 + 800 + 150)


class ComplaintTests(Base):
    def setUp(self):
        super().setUp()
        self.t = Tenancy.objects.create(room=self.room, tenant=self.sk, monthly_rent=5000)

    def test_quick_report_and_reply(self):
        self.login(self.sk)
        r = self.client.post(reverse("complaint_create"), {"category": "water_leak", "description": "", "urgent": "on"})
        c = Complaint.objects.get()
        self.assertRedirects(r, reverse("complaint_detail", args=[c.pk]))
        self.assertIn("leaking", c.description); self.assertTrue(c.urgent)
        self.assertTrue(Notification.objects.filter(user=self.ll, title__startswith="URGENT").exists())
        self.login(self.ll)
        self.client.post(reverse("complaint_reply", args=[c.pk]), {"body": "Plumber coming at 5"})
        c.refresh_from_db(); self.assertEqual(c.status, "in_progress")
        self.client.post(reverse("complaint_status", args=[c.pk]), {"status": "resolved"})
        c.refresh_from_db(); self.assertIsNotNone(c.resolved_at)
        self.login(self.sk)
        self.assertEqual(self.client.post(reverse("complaint_status", args=[c.pk]), {"status": "open"}).status_code, 403)
        self.login(self.sk2)
        self.assertEqual(self.client.get(reverse("complaint_detail", args=[c.pk])).status_code, 403)

    def test_non_tenant_cannot_report(self):
        self.login(self.sk2)
        r = self.client.post(reverse("complaint_create"), {"category": "other", "description": "x"})
        self.assertRedirects(r, reverse("join_room"))


class PageSmokeTests(Base):
    """Every page renders for every role (catches template/context errors)."""

    def test_pages(self):
        t = Tenancy.objects.create(room=self.room, tenant=self.sk, monthly_rent=5000, internet_fee=300, last_meter_reading=5, electricity_rate=9, start_date=date.today() - timedelta(days=45))
        run_billing_cycle(date.today().replace(day=1) + timedelta(days=3))
        bill = t.bills.first()
        c = Complaint.objects.create(tenancy=t, category="internet", description="down")
        conv = Conversation.objects.create(room=self.room, renter=self.sk, landlord=self.ll)
        Message.objects.create(conversation=conv, sender=self.sk, body="<b>hi</b>")
        Application.objects.create(room=self.room, seeker=self.sk2, message="x")
        common = ["landing", "room_list", "notifications", "inbox", "profile", "password_change", "dashboard", "bills", "complaints"]
        for u, names in {
            self.ll: common + ["my_rooms", "room_create", "tenants_list", "tenant_add", "landlord_applications"],
            self.sk: common + ["saved_rooms", "my_applications", "tenant_room"],
            self.sk2: common + ["saved_rooms", "my_applications", "join_room"],
        }.items():
            self.login(u)
            for n in names:
                self.assertEqual(self.client.get(reverse(n)).status_code, 200, f"{u.email} {n}")
            self.assertEqual(self.client.get(reverse("room_list") + "?view=map").status_code, 200)
            self.assertEqual(self.client.get(reverse("room_detail", args=[self.room.pk])).status_code, 200)
        self.login(self.ll)
        for url in (reverse("room_edit", args=[self.room.pk]), reverse("tenant_detail", args=[t.pk]), reverse("tenant_edit", args=[t.pk]),
                    reverse("bill_detail", args=[bill.pk]), reverse("complaint_detail", args=[c.pk]), reverse("chat_thread", args=[conv.pk]),
                    reverse("room_delete", args=[self.room.pk])):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.login(self.sk)
        r = self.client.get(reverse("chat_thread", args=[conv.pk]))
        self.assertContains(r, "&lt;b&gt;hi&lt;/b&gt;")  # escaped
        for url in (reverse("bill_detail", args=[bill.pk]), reverse("complaint_detail", args=[c.pk])):
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(reverse("dashboard")), "Report a problem")
        self.assertEqual(self.client.get("/nope/").status_code, 404)

    def test_nav_differs_by_role(self):
        self.login(self.ll); self.assertContains(self.client.get(reverse("dashboard")), "My rooms")
        self.login(self.sk2); r = self.client.get(reverse("dashboard")); self.assertNotContains(r, "My rooms"); self.assertContains(r, "Find rooms")


class ChatSocketTests(TransactionTestCase):
    def setUp(self):
        self.ll = mkuser("ll@x.com", "landlord", "Ram Landlord")
        self.sk = mkuser("sk@x.com", "roomseeker", "Sita Seeker")
        self.other = mkuser("o@x.com", "roomseeker", "Oth Er")
        self.room = Room.objects.create(landlord=self.ll, title="R", description="d", price=5000, address="a")
        self.conv = Conversation.objects.create(room=self.room, renter=self.sk, landlord=self.ll)
        self.app = URLRouter(websocket_urlpatterns)

    def comm(self, user, path):
        c = WebsocketCommunicator(self.app, path)
        c.scope["user"] = user
        return c

    async def test_realtime_roundtrip_and_isolation(self):
        a = self.comm(self.sk, f"/ws/chat/{self.conv.pk}/"); b = self.comm(self.ll, f"/ws/chat/{self.conv.pk}/")
        notify_ll = self.comm(self.ll, "/ws/notify/")
        self.assertTrue((await a.connect())[0]); self.assertTrue((await b.connect())[0]); self.assertTrue((await notify_ll.connect())[0])
        await a.send_json_to({"type": "message", "body": "  Namaste <script>  "})
        m1, m2 = await a.receive_json_from(), await b.receive_json_from()
        self.assertEqual(m1["body"], "Namaste <script>"); self.assertEqual(m2["sender"], self.sk.pk)
        alert = await notify_ll.receive_json_from()
        self.assertEqual(alert["type"], "chat_alert")
        await b.send_json_to({"type": "read"})
        read = await a.receive_json_from()
        self.assertEqual(read["type"], "read")
        self.assertEqual(await sync_to_async(Message.objects.count)(), 1)
        self.assertIsNotNone((await sync_to_async(Message.objects.get)()).read_at)
        outsider = self.comm(self.other, f"/ws/chat/{self.conv.pk}/")
        ok, code = await outsider.connect()
        self.assertFalse(ok)
        anon = WebsocketCommunicator(self.app, f"/ws/chat/{self.conv.pk}/")
        from django.contrib.auth.models import AnonymousUser
        anon.scope["user"] = AnonymousUser()
        self.assertFalse((await anon.connect())[0])
        for c in (a, b, notify_ll):
            await c.disconnect()

    async def test_fixed_room_blocks_other_renter_but_not_tenant(self):
        await sync_to_async(Tenancy.objects.create)(room=self.room, tenant=self.other, monthly_rent=1)
        await sync_to_async(Room.objects.filter(pk=self.room.pk).update)(status="fixed")
        a = self.comm(self.sk, f"/ws/chat/{self.conv.pk}/")
        await a.connect()
        await a.send_json_to({"type": "message", "body": "hello?"})
        self.assertEqual((await a.receive_json_from())["type"], "error")
        self.assertEqual(await sync_to_async(Message.objects.count)(), 0)
        await a.disconnect()
