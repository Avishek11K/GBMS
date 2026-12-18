import base64
import json
from datetime import date, timedelta
from unittest import mock

from django.core import mail, signing
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from pyapp.services import gateways as gw
from pyapp.models import Bill, BillItem, Notification, OnlinePayment, Payment, PaymentSettings, Profile, Room, Tenancy
from pyapp.services.payments import reconcile_pending
from pyapp.tests.test_flows import PW, mkuser

PAY = {"MODE": "sandbox", "ESEWA_PRODUCT_CODE": "EPAYTEST", "ESEWA_SECRET": "8gBm/:&EnhH.1/q",
       "KHALTI_SECRET": "khalti-test-secret", "MIN_AMOUNT": 10, "SITE_URL": ""}
SECRET = PAY["ESEWA_SECRET"]


def resp(status=200, data=None):
    m = mock.Mock(status_code=status)
    m.json.return_value = data or {}
    m.raise_for_status.return_value = None
    return m


def esewa_callback(op, status="COMPLETE", amount=None, uuid=None, secret=SECRET):
    payload = {"transaction_code": "000AV7F", "status": status, "total_amount": amount or f"{op.amount}.0",
               "transaction_uuid": uuid or op.ref, "product_code": "EPAYTEST",
               "signed_field_names": "transaction_code,status,total_amount,transaction_uuid,product_code,signed_field_names"}
    msg = ",".join(f"{n}={payload[n]}" for n in payload["signed_field_names"].split(","))
    payload["signature"] = gw.esewa_signature(secret, msg)
    return base64.b64encode(json.dumps(payload).encode()).decode()


@override_settings(PAYMENTS=PAY)
class PaymentBase(TestCase):
    def setUp(self):
        cache.clear(); cache.set("gbms:billing_tick", 1, 3600)
        self.ll = mkuser("ll@x.com", "landlord", "Ram Landlord")
        self.t1 = mkuser("t1@x.com", "tenant", "Sita Tenant")
        self.t2 = mkuser("t2@x.com", "tenant", "Hari Other")
        self.room = Room.objects.create(landlord=self.ll, title="Room A", description="d", price=5000, address="Ktm")
        self.ten = Tenancy.objects.create(room=self.room, tenant=self.t1, monthly_rent=5000, start_date=date.today() - timedelta(days=40), electricity_mode="included")
        self.bill = Bill.objects.create(tenancy=self.ten, month=date.today().replace(day=1), due_date=date.today())
        BillItem.objects.create(bill=self.bill, label="Rent", amount=5000, kind="rent")
        self.bill.recalc()

    def login(self, u):
        self.client.logout(); assert self.client.login(username=u.email, password=PW)

    def start(self, gateway, amount=5000, user=None):
        self.login(user or self.t1)
        return self.client.post(reverse("pay_start", args=[self.bill.pk]), {"gateway": gateway, "amount": amount})


@override_settings(PAYMENTS=PAY)
class EsewaTests(PaymentBase):
    def test_start_builds_signed_form(self):
        r = self.start("esewa", 3000)
        self.assertContains(r, "rc-epay.esewa.com.np")
        op = OnlinePayment.objects.get()
        self.assertEqual((op.status, op.amount, op.source), ("initiated", 3000, "platform"))
        f = r.context["fields"]
        self.assertEqual(f["signature"], gw.esewa_signature(SECRET, f"total_amount=3000,transaction_uuid={op.ref},product_code=EPAYTEST"))
        self.assertTrue(f["success_url"].endswith(f"/payments/esewa/{op.ref}/success/"))
        self.assertIn("esewa.com.np", r.headers["Content-Security-Policy"])
        self.assertIn("no-store", r["Cache-Control"])

    @mock.patch("pyapp.services.gateways.requests.get")
    def test_success_credits_bill_once(self, get):
        get.return_value = resp(200, {"status": "COMPLETE", "ref_id": "0001TS9"})
        self.start("esewa", 3000)
        op = OnlinePayment.objects.get()
        url = reverse("esewa_success", args=[op.ref]) + "?data=" + esewa_callback(op)
        r = self.client.get(url)
        self.assertRedirects(r, reverse("bill_detail", args=[self.bill.pk]))
        self.bill.refresh_from_db(); op.refresh_from_db()
        self.assertEqual((op.status, self.bill.status, self.bill.paid_amount), ("success", "partial", 3000))
        pay = Payment.objects.get()
        self.assertEqual((pay.method, pay.reference, pay.amount), ("esewa", "000AV7F", 3000))
        self.assertTrue(Notification.objects.filter(user=self.ll, title__startswith="Rent received online").exists())
        self.assertTrue(Notification.objects.filter(user=self.t1, title="Payment successful").exists())
        self.client.get(url)  # replay / refresh
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(self.client.get(reverse("receipt", args=[pay.pk])).status_code, 200)

    @mock.patch("pyapp.services.gateways.requests.get")
    def test_forged_or_mismatched_callbacks_rejected(self, get):
        get.return_value = resp(200, {"status": "COMPLETE"})
        self.start("esewa", 3000)
        op = OnlinePayment.objects.get()
        bad = {
            "wrong secret": esewa_callback(op, secret="attacker-key"),
            "other uuid": esewa_callback(op, uuid="GBsomethingelse"),
            "cheaper amount": esewa_callback(op, amount="10.0"),
            "garbage": "bm90LWpzb24=",
        }
        for name, data in bad.items():
            self.client.get(reverse("esewa_success", args=[op.ref]) + "?data=" + data)
            self.assertEqual(Payment.objects.count(), 0, name)
        op.refresh_from_db(); self.assertEqual(op.status, "initiated")

    @mock.patch("pyapp.services.gateways.requests.get")
    def test_status_api_disagreement_and_outage(self, get):
        self.start("esewa", 3000); op = OnlinePayment.objects.get()
        get.return_value = resp(200, {"status": "PENDING"})
        self.client.get(reverse("esewa_success", args=[op.ref]) + "?data=" + esewa_callback(op))
        op.refresh_from_db(); self.assertEqual((op.status, Payment.objects.count()), ("pending", 0))
        import requests
        get.side_effect = requests.ConnectionError("down")  # signed callback still trusted when status API is down
        self.client.get(reverse("esewa_success", args=[op.ref]) + "?data=" + esewa_callback(op))
        self.assertEqual(Payment.objects.count(), 1)

    def test_failure_url_cancels(self):
        self.start("esewa"); op = OnlinePayment.objects.get()
        self.client.get(reverse("esewa_failure", args=[op.ref]))
        op.refresh_from_db(); self.assertEqual(op.status, "canceled"); self.assertEqual(Payment.objects.count(), 0)

    @mock.patch("pyapp.services.gateways.requests.get")
    def test_no_data_falls_back_to_status_api(self, get):
        get.return_value = resp(200, {"status": "COMPLETE", "ref_id": "REF123"})
        self.start("esewa", 2000); op = OnlinePayment.objects.get()
        self.client.get(reverse("esewa_success", args=[op.ref]))
        self.assertEqual(Payment.objects.get().reference, "REF123")


@override_settings(PAYMENTS=PAY)
class KhaltiTests(PaymentBase):
    INIT = {"pidx": "pidx123", "payment_url": "https://test-pay.khalti.com/?pidx=pidx123", "expires_in": 1800}

    @mock.patch("pyapp.services.gateways.requests.post")
    def test_full_flow(self, post):
        post.return_value = resp(200, self.INIT)
        r = self.start("khalti", 4000)
        self.assertRedirects(r, self.INIT["payment_url"], fetch_redirect_response=False)
        args, kw = post.call_args
        self.assertTrue(args[0].endswith("/epayment/initiate/"))
        self.assertEqual(kw["json"]["amount"], 400000)  # paisa
        self.assertEqual(kw["headers"]["Authorization"], "Key khalti-test-secret")
        op = OnlinePayment.objects.get(); self.assertEqual(op.pidx, "pidx123")
        post.return_value = resp(200, {"pidx": "pidx123", "status": "Completed", "total_amount": 400000, "transaction_id": "TXN9"})
        r = self.client.get(reverse("khalti_return", args=[op.ref]) + "?pidx=FORGED&status=Completed")
        self.assertEqual(post.call_args[1]["json"], {"pidx": "pidx123"})  # uses OUR pidx, ignores query
        self.bill.refresh_from_db()
        self.assertEqual((self.bill.paid_amount, Payment.objects.get().reference), (4000, "TXN9"))
        self.client.get(reverse("khalti_return", args=[op.ref]))
        self.assertEqual(Payment.objects.count(), 1)

    @mock.patch("pyapp.services.gateways.requests.post")
    def test_pending_cancelled_wrong_amount(self, post):
        post.return_value = resp(200, self.INIT)
        self.start("khalti", 4000); op = OnlinePayment.objects.get()
        for data, expect in [({"status": "Pending"}, "pending"), ({"status": "Completed", "total_amount": 1000}, "failed")]:
            post.return_value = resp(200, data)
            self.client.get(reverse("khalti_return", args=[op.ref]))
            op.refresh_from_db(); self.assertEqual(op.status, expect); self.assertEqual(Payment.objects.count(), 0)
        op.status = "initiated"; op.save()
        post.return_value = resp(200, {"status": "User canceled"})
        self.client.get(reverse("khalti_return", args=[op.ref]))
        op.refresh_from_db(); self.assertEqual(op.status, "canceled")

    @mock.patch("pyapp.services.gateways.requests.post")
    def test_khalti_down_marks_failed_without_charge(self, post):
        import requests
        post.side_effect = requests.ConnectionError("down")
        r = self.start("khalti", 4000)
        self.assertRedirects(r, reverse("bill_detail", args=[self.bill.pk]))
        self.assertEqual(OnlinePayment.objects.get().status, "failed")

    @mock.patch("pyapp.services.gateways.requests.post")
    def test_reconcile_confirms_abandoned_payment(self, post):
        post.return_value = resp(200, self.INIT)
        self.start("khalti", 5000); op = OnlinePayment.objects.get()
        OnlinePayment.objects.filter(pk=op.pk).update(created_at=timezone.now() - timedelta(minutes=10))
        post.return_value = resp(200, {"status": "Completed", "total_amount": 500000, "transaction_id": "T1"})
        self.assertEqual(reconcile_pending(), 1)
        self.bill.refresh_from_db(); self.assertEqual(self.bill.status, "paid")

    @mock.patch("pyapp.services.gateways.requests.post")
    def test_manual_check_button_access(self, post):
        post.return_value = resp(200, self.INIT)
        self.start("khalti", 4000); op = OnlinePayment.objects.get()
        post.return_value = resp(200, {"status": "Pending"})
        self.login(self.t2); self.assertEqual(self.client.post(reverse("payment_check", args=[op.pk])).status_code, 403)
        self.login(self.ll); self.client.post(reverse("payment_check", args=[op.pk]))
        self.login(self.t1); self.client.post(reverse("payment_check", args=[op.pk]))


@override_settings(PAYMENTS=PAY)
class ValidationAndAccessTests(PaymentBase):
    def test_bad_amounts_and_gateways(self):
        for amount in (5, 5001, "abc", ""):
            self.start("esewa", amount)
        self.start("paypal", 100)
        self.assertEqual(OnlinePayment.objects.count(), 0)
        with override_settings(PAYMENTS={**PAY, "KHALTI_SECRET": ""}):
            self.start("khalti", 100); self.assertEqual(OnlinePayment.objects.count(), 0)

    def test_only_the_tenant_can_pay(self):
        self.assertEqual(self.start("esewa", 100, user=self.t2).status_code, 404)
        self.assertEqual(self.start("esewa", 100, user=self.ll).status_code, 403)
        self.assertEqual(OnlinePayment.objects.count(), 0)

    def test_paid_bill_cannot_be_paid_again(self):
        Payment.objects.create(bill=self.bill, amount=5000, method="cash"); self.bill.recalc()
        self.start("esewa", 100); self.assertEqual(OnlinePayment.objects.count(), 0)

    def test_attempt_throttle(self):
        for _ in range(14):
            self.start("esewa", 100)
        self.assertEqual(OnlinePayment.objects.count(), 12)

    def test_bill_page_shows_gateways_only_to_tenant(self):
        self.login(self.t1); r = self.client.get(reverse("bill_detail", args=[self.bill.pk]))
        self.assertContains(r, "Pay with eSewa"); self.assertContains(r, "Pay with Khalti")
        self.login(self.ll); self.assertNotContains(self.client.get(reverse("bill_detail", args=[self.bill.pk])), "Pay with eSewa")

    def test_receipt_access(self):
        p = Payment.objects.create(bill=self.bill, amount=100, method="cash")
        self.login(self.t2); self.assertEqual(self.client.get(reverse("receipt", args=[p.pk])).status_code, 403)
        for u in (self.t1, self.ll):
            self.login(u); self.assertContains(self.client.get(reverse("receipt", args=[p.pk])), p.receipt_no)

    def test_payment_lists(self):
        Payment.objects.create(bill=self.bill, amount=1200, method="esewa", reference="REF-ONLY-ONE")
        self.login(self.ll); r = self.client.get(reverse("payments")); self.assertContains(r, "REF-ONLY-ONE"); self.assertEqual(r.context["totals"]["online"], 1200)
        self.login(self.t1); self.assertContains(self.client.get(reverse("payments")), "REF-ONLY-ONE")
        self.login(self.t2); self.assertNotContains(self.client.get(reverse("payments")), "REF-ONLY-ONE")


@override_settings(PAYMENTS={**PAY, "ESEWA_PRODUCT_CODE": "", "ESEWA_SECRET": "", "KHALTI_SECRET": ""})
class LandlordKeysTests(PaymentBase):
    def test_no_gateways_until_landlord_configures(self):
        self.assertEqual(gw.available_gateways(self.ll), [])
        self.login(self.t1); self.assertContains(self.client.get(reverse("bill_detail", args=[self.bill.pk])), "enabled by your landlord")

    def test_settings_encrypts_and_enables_gateways(self):
        self.login(self.ll)
        r = self.client.post(reverse("payment_settings"), {"esewa_merchant_code": "MYSHOP", "esewa_secret": "s3cret-esewa", "khalti_secret": "live_secret_key_abc",
                             "esewa_id": "9800000001", "khalti_id": "", "bank_details": "NIC Asia 123"})
        self.assertRedirects(r, reverse("payment_settings"))
        ps = PaymentSettings.objects.get(landlord=self.ll)
        self.assertNotIn("s3cret-esewa", ps.esewa_secret_enc); self.assertNotIn("live_secret_key_abc", ps.khalti_secret_enc)
        self.assertEqual((ps.esewa_secret, ps.khalti_secret), ("s3cret-esewa", "live_secret_key_abc"))
        page = self.client.get(reverse("payment_settings")); self.assertNotContains(page, "s3cret-esewa"); self.assertNotContains(page, "live_secret_key_abc")
        self.assertEqual([g["key"] for g in gw.available_gateways(self.ll)], ["esewa", "khalti"])
        self.assertEqual(gw.creds_for(self.ll, "esewa")["source"], "own")
        # blank secret keeps old key; clear removes
        self.client.post(reverse("payment_settings"), {"esewa_merchant_code": "MYSHOP", "esewa_secret": "", "esewa_id": "", "khalti_id": "", "bank_details": ""})
        self.assertEqual(PaymentSettings.objects.get().esewa_secret, "s3cret-esewa")
        self.client.post(reverse("payment_settings"), {"clear_esewa": "on", "clear_khalti": "on"})
        self.assertEqual(gw.available_gateways(self.ll), [])

    def test_code_without_secret_rejected_and_tenant_blocked(self):
        self.login(self.ll)
        r = self.client.post(reverse("payment_settings"), {"esewa_merchant_code": "X"})
        self.assertContains(r, "Enter the eSewa secret key")
        self.login(self.t1); self.assertEqual(self.client.get(reverse("payment_settings")).status_code, 403)

    @mock.patch("pyapp.services.gateways.requests.get")
    def test_payment_uses_landlords_own_merchant(self, get):
        ps = PaymentSettings.objects.create(landlord=self.ll, esewa_merchant_code="MYSHOP"); ps.set_esewa_secret("mine"); ps.save()
        r = self.start("esewa", 1000); op = OnlinePayment.objects.get()
        self.assertEqual((op.source, r.context["fields"]["product_code"]), ("own", "MYSHOP"))
        get.return_value = resp(200, {"status": "COMPLETE"})
        data = esewa_callback(op, secret="mine"); data = json.loads(base64.b64decode(data)); data["product_code"] = "MYSHOP"
        msg = ",".join(f"{n}={data[n]}" for n in data["signed_field_names"].split(",") if n != "signature")
        data["signature"] = gw.esewa_signature("mine", msg)
        self.client.get(reverse("esewa_success", args=[op.ref]) + "?data=" + base64.b64encode(json.dumps(data).encode()).decode())
        self.assertEqual(Payment.objects.count(), 1)

    def test_encryption_unreadable_after_key_change(self):
        ps = PaymentSettings.objects.create(landlord=self.ll); ps.set_khalti_secret("abc"); ps.save()
        with override_settings(SECRET_KEY="another-key"):
            self.assertEqual(PaymentSettings.objects.get().khalti_secret, "")


@override_settings(PAYMENTS=PAY)
class ExportAndVerifyTests(PaymentBase):
    def test_csv_export_is_safe_and_landlord_only(self):
        self.t1.first_name = "=HYPERLINK(1)"; self.t1.save()
        Payment.objects.create(bill=self.bill, amount=700, method="cash", note="@evil")
        self.login(self.ll)
        r = self.client.get(reverse("export_csv") + "?kind=payments")
        body = r.content.decode(); self.assertIn("'=HYPERLINK(1)", body); self.assertIn("'@evil", body)
        self.assertIn("text/csv", r["Content-Type"])
        self.assertContains(self.client.get(reverse("export_csv") + "?kind=bills&month=" + date.today().strftime("%Y-%m")), "Room A")
        self.assertEqual(self.client.get(reverse("export_csv") + "?kind=bills&month=junk").status_code, 200)
        self.login(self.t1); self.assertEqual(self.client.get(reverse("export_csv")).status_code, 403)

    def test_email_verification(self):
        r = self.client.post(reverse("register"), {"full_name": "New User", "email": "new@x.com", "phone": "9811111111", "role": "roomseeker", "password1": PW, "password2": PW})
        u = Profile.objects.get(user__email="new@x.com")
        self.assertFalse(u.email_verified)
        self.assertEqual(len(mail.outbox), 1)
        link = [l for l in mail.outbox[0].body.splitlines() if "/verify-email/" in l][0]
        self.assertContains(self.client.get(reverse("dashboard")), "verify your email")
        self.client.get(link[link.index("/verify-email/"):])
        u.refresh_from_db(); self.assertTrue(u.email_verified)
        self.assertNotContains(self.client.get(reverse("dashboard")), "verify your email")

    def test_verification_token_tampering(self):
        p = Profile.objects.get(user=self.t1)
        for tok in ("garbage", signing.dumps({"u": self.t1.pk, "e": "other@x.com"}, salt="verify-email"), signing.dumps({"u": self.t1.pk, "e": self.t1.email}, salt="wrong-salt")):
            self.client.get(reverse("verify_email", args=[tok]))
            p.refresh_from_db(); self.assertFalse(p.email_verified)
        self.login(self.t1)
        self.client.post(reverse("resend_verification")); self.client.post(reverse("resend_verification"))
        self.assertEqual(len(mail.outbox), 1)  # 60s cooldown
