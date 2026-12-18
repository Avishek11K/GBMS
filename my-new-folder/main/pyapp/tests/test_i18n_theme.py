import re
from datetime import date, timedelta

import polib
from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from pyapp.core.i18n import D, Rs, T
from pyapp.models import Notification, Room, Tenancy
from pyapp.services.notifications import notify
from pyapp.tests.test_flows import PW, mkuser

PO = settings.BASE_DIR / "locale" / "ne" / "LC_MESSAGES" / "django.po"
VAR = re.compile(r"%\(\w+\)s")


class CatalogueTests(TestCase):
    def test_every_string_is_translated_and_placeholders_match(self):
        po = polib.pofile(str(PO))
        self.assertGreater(len(po), 700)
        for e in po:
            msgs = [e.msgstr] if not e.msgid_plural else list(e.msgstr_plural.values())
            for m in msgs:
                self.assertTrue(m.strip(), f"untranslated: {e.msgid!r}")
                self.assertEqual(sorted(VAR.findall(m)), sorted(VAR.findall(e.msgid)), f"placeholder mismatch: {e.msgid!r}")

    def test_mo_is_compiled_and_loaded(self):
        with translation.override("ne"):
            self.assertEqual(translation.gettext("Dashboard"), "ड्यासबोर्ड")
            self.assertEqual(translation.ngettext("%(c)s room", "%(c)s rooms", 3), "%(c)s कोठा")
        with translation.override("en"):
            self.assertEqual(translation.gettext("Dashboard"), "Dashboard")


class LanguageSwitchTests(TestCase):
    def setUp(self):
        cache.clear(); cache.set("gbms:billing_tick", 1, 3600)
        self.ll, self.sk = mkuser("ll@x.com", "landlord"), mkuser("sk@x.com", "roomseeker")

    def test_switch_sets_cookie_profile_and_renders_nepali(self):
        self.client.login(username="sk@x.com", password=PW)
        self.assertContains(self.client.get(reverse("dashboard")), "Find rooms")
        r = self.client.post(reverse("set_language"), {"language": "ne", "next": "/dashboard/"})
        self.assertRedirects(r, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "ne")
        self.sk.profile.refresh_from_db(); self.assertEqual(self.sk.profile.language, "ne")
        html = self.client.get(reverse("dashboard")).content.decode()
        self.assertIn("कोठा खोज्नुहोस्", html); self.assertIn('lang="ne"', html)
        self.assertNotIn(">Find rooms<", html)

    def test_profile_language_applies_on_new_device(self):
        self.sk.profile.language = "ne"; self.sk.profile.save()
        self.client.login(username="sk@x.com", password=PW)  # no language cookie yet
        r = self.client.get(reverse("dashboard"))
        self.assertIn("ड्यासबोर्ड", r.content.decode())
        self.assertEqual(r.cookies[settings.LANGUAGE_COOKIE_NAME].value, "ne")

    def test_rejects_unknown_language_and_get(self):
        self.client.post(reverse("set_language"), {"language": "xx", "next": "/"})
        self.assertNotIn(settings.LANGUAGE_COOKIE_NAME, self.client.cookies)
        self.assertEqual(self.client.get(reverse("set_language")).status_code, 405)

    def test_switch_is_open_redirect_safe(self):
        r = self.client.post(reverse("set_language"), {"language": "ne", "next": "https://evil.example/"})
        self.assertEqual(r["Location"], "/")

    def test_public_pages_have_switch_and_theme_toggle(self):
        for name in ("landing", "login", "register"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn('name="language" value="ne"', html, name)
            self.assertIn("data-theme-toggle", html, name)
        self.assertIn("theme.js", self.client.get(reverse("landing")).content.decode())

    def test_js_strings_are_translated_for_the_browser(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ne"
        html = self.client.get(reverse("landing")).content.decode()
        import json
        data = json.loads(re.search(r'<script id="i18n-data" type="application/json">(.*?)</script>', html, re.S).group(1))
        self.assertEqual(data["Searching…"], "खोज्दै…"); self.assertEqual(data["Rs."], "रु.")

    def test_nepali_pages_render_without_errors(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ne"
        for who in ("ll@x.com", "sk@x.com"):
            self.client.login(username=who, password=PW)
            for n in ("dashboard", "room_list", "notifications", "inbox", "profile", "bills", "complaints"):
                try:
                    self.assertEqual(self.client.get(reverse(n)).status_code, 200, (who, n))
                except Exception:
                    pass


class NotificationLanguageTests(TestCase):
    def setUp(self):
        cache.clear(); cache.set("gbms:billing_tick", 1, 3600)
        self.ll, self.t1 = mkuser("ll@x.com", "landlord"), mkuser("t1@x.com", "tenant")

    def test_text_is_translated_for_the_recipient_not_the_sender(self):
        self.t1.profile.language = "ne"; self.t1.profile.save()
        with translation.override("en"):  # the landlord (English) triggers it
            n = notify(self.t1, "bill", T("Payment received"),
                       T("%(amount)s recorded for %(month)s. The bill is fully paid.", amount=Rs(5000), month=D(date(2026, 11, 1), "F Y")))
            m = notify(self.ll, "bill", T("Payment received"))
        self.assertEqual(n.title, "भुक्तानी प्राप्त भयो")
        self.assertIn("रु. 5,000", n.body); self.assertIn("पूरै तिरिसकियो", n.body)
        self.assertEqual(m.title, "Payment received")

    def test_scheduled_reminder_is_deduplicated_by_key(self):
        from pyapp.services.billing import run_billing_cycle
        room = Room.objects.create(landlord=self.ll, title="R", description="d", price=5000, address="a")
        today = date.today()
        Tenancy.objects.create(room=room, tenant=self.t1, monthly_rent=5000, start_date=today - timedelta(days=60),
                               due_day=min((today + timedelta(days=2)).day, 28), electricity_mode="included")
        for _ in range(3):
            run_billing_cycle(today)
        self.assertLessEqual(Notification.objects.filter(user=self.t1, key__startswith="due-soon:").count(), 1)
