"""eSewa ePay v2 and Khalti ePayment v2 clients.

Docs: https://developer.esewa.com.np/pages/Epay  |  https://docs.khalti.com/khalti-epayment/
Nothing here trusts the browser: eSewa callbacks are HMAC-verified, Khalti results are
confirmed with the server-side lookup API.
"""
import base64
import hashlib
import hmac
import json
import re
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

TIMEOUT = 15

URLS = {
    "sandbox": {
        "esewa_form": "https://rc-epay.esewa.com.np/api/epay/main/v2/form",
        "esewa_status": "https://rc.esewa.com.np/api/epay/transaction/status/",
        "khalti": "https://dev.khalti.com/api/v2/epayment/",
    },
    "live": {
        "esewa_form": "https://epay.esewa.com.np/api/epay/main/v2/form",
        "esewa_status": "https://esewa.com.np/api/epay/transaction/status/",
        "khalti": "https://khalti.com/api/v2/epayment/",
    },
}


class GatewayError(Exception):
    """Gateway unreachable / refused / returned something invalid."""


def _urls():
    return URLS["live" if settings.PAYMENTS["MODE"] == "live" else "sandbox"]


# ------------------------------------------------------------ credentials
def creds_for(landlord, gateway):
    """Landlord's own merchant keys win; otherwise optional platform keys; else None."""
    from pyapp.models import PaymentSettings

    ps = PaymentSettings.objects.filter(landlord=landlord).first()
    cfg = settings.PAYMENTS
    if gateway == "esewa":
        if ps and ps.esewa_merchant_code and ps.esewa_secret:
            return {"code": ps.esewa_merchant_code, "secret": ps.esewa_secret, "source": "own"}
        if cfg["ESEWA_PRODUCT_CODE"] and cfg["ESEWA_SECRET"]:
            return {"code": cfg["ESEWA_PRODUCT_CODE"], "secret": cfg["ESEWA_SECRET"], "source": "platform"}
    elif gateway == "khalti":
        if ps and ps.khalti_secret:
            return {"secret": ps.khalti_secret, "source": "own"}
        if cfg["KHALTI_SECRET"]:
            return {"secret": cfg["KHALTI_SECRET"], "source": "platform"}
    return None


def simulator_enabled():
    return bool(settings.PAYMENTS.get("SIMULATOR"))


def available_gateways(landlord):
    out = []
    if creds_for(landlord, "esewa"):
        out.append({"key": "esewa", "label": "eSewa"})
    if creds_for(landlord, "khalti"):
        out.append({"key": "khalti", "label": "Khalti"})
    if simulator_enabled():
        out.append({"key": "demo", "label": "Test gateway (no real money)"})
    return out


def creds_for_op(op):
    """Credentials used when the payment was started (falls back to current ones)."""
    return creds_for(op.bill.tenancy.room.landlord, op.gateway)


# ------------------------------------------------------------------ eSewa
def esewa_signature(secret, message):
    digest = hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def esewa_build_form(creds, op, success_url, failure_url):
    """Returns (action_url, fields) for the auto-submitting POST form."""
    amount = str(op.amount)
    fields = {
        "amount": amount, "tax_amount": "0", "total_amount": amount, "transaction_uuid": op.ref,
        "product_code": creds["code"], "product_service_charge": "0", "product_delivery_charge": "0",
        "success_url": success_url, "failure_url": failure_url,
        "signed_field_names": "total_amount,transaction_uuid,product_code",
    }
    msg = f"total_amount={amount},transaction_uuid={op.ref},product_code={creds['code']}"
    fields["signature"] = esewa_signature(creds["secret"], msg)
    return _urls()["esewa_form"], fields


REQUIRED_SIGNED = {"transaction_uuid", "total_amount", "status", "product_code"}


def esewa_decode_callback(data_b64, creds):
    """Decode + verify the ?data= payload eSewa redirects back with. Raises GatewayError if forged."""
    try:
        raw = base64.b64decode(data_b64 + "=" * (-len(data_b64) % 4), validate=False)
        payload = json.loads(raw.decode())
        names = [n.strip() for n in str(payload["signed_field_names"]).split(",")]
        msg = ",".join(f"{n}={payload[n]}" for n in names)
        sig = str(payload["signature"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise GatewayError("Malformed eSewa response.")
    if not REQUIRED_SIGNED.issubset(names):
        raise GatewayError("eSewa response did not sign the required fields.")
    if not hmac.compare_digest(esewa_signature(creds["secret"], msg), sig):
        raise GatewayError("eSewa signature mismatch.")
    return payload


def parse_amount(value):
    """'1,000.0' / '100' / 100 -> Decimal."""
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        return None


def esewa_status(creds, op):
    try:
        r = requests.get(_urls()["esewa_status"], params={
            "product_code": creds["code"], "total_amount": op.amount, "transaction_uuid": op.ref}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as e:
        raise GatewayError(f"eSewa status check failed: {e}")


# ----------------------------------------------------------------- Khalti
def _khalti_headers(creds):
    return {"Authorization": f"Key {creds['secret']}", "Content-Type": "application/json"}


def khalti_initiate(creds, op, return_url, website_url, order_name, customer):
    body = {
        "return_url": return_url, "website_url": website_url, "amount": op.amount * 100,  # paisa
        "purchase_order_id": op.ref, "purchase_order_name": order_name[:100],
    }
    info = {k: v for k, v in customer.items() if v}
    if info:
        body["customer_info"] = info
    try:
        r = requests.post(_urls()["khalti"] + "initiate/", json=body, headers=_khalti_headers(creds), timeout=TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        raise GatewayError(f"Could not reach Khalti: {e}")
    if r.status_code != 200 or not data.get("pidx") or not data.get("payment_url"):
        raise GatewayError(f"Khalti refused the request: {str(data)[:200]}")
    return data


def khalti_lookup(creds, pidx):
    try:
        r = requests.post(_urls()["khalti"] + "lookup/", json={"pidx": pidx}, headers=_khalti_headers(creds), timeout=TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        raise GatewayError(f"Khalti lookup failed: {e}")
    if r.status_code != 200 or "status" not in data:
        raise GatewayError(f"Khalti lookup error: {str(data)[:200]}")
    return data


def valid_khalti_phone(phone):
    return phone if re.fullmatch(r"9[78]\d{8}", phone or "") else ""
