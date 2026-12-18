# GBMS - Gharbhanda Management System

Rent management for Nepal: **landlords** list rooms and collect rent, **room seekers** find rooms near a place and apply, **tenants** see bills, pay online and report problems.
Django 5/6 + Channels (realtime chat) + SQLite. No CDN needed (icons and map library are bundled); only the map tiles come from OpenStreetMap.

## Run it
```bash
cd main
python -m venv venv && source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo            # demo users + 10 rooms with photos (optional)
python manage.py runserver            # Daphne/ASGI is used automatically, so chat works
```
Open http://127.0.0.1:8000 . Demo logins (password `Demo@12345`): `landlord@demo.com`, `tenant@demo.com`, `seeker@demo.com`.

## Language (English / नेपाली) and theme (light / dark)
* The **EN | नेपाली** switch and the **sun/moon** button are in the top bar, on the landing page and on the login/register pages.
* The language choice is saved in a cookie and on the user's profile, so it follows the user to another device. Notifications and emails are written in **the recipient's** language (a landlord using English can notify a tenant who uses Nepali).
* The theme follows your device setting the first time, then remembers your choice. The map darkens with the theme.
* All 800+ texts (pages, forms, messages, notifications, map/chat scripts) are translated. To change or add translations edit `main/locale/ne/LC_MESSAGES/django.po` (any text editor or Poedit), then run `python tools/build_locale.py` which also picks up new strings and rebuilds `django.mo`. `python tools/build_locale.py --missing` lists untranslated strings. To add a language, add it to `LANGUAGES` in settings and create `locale/<code>/LC_MESSAGES/django.po`.

## Location and map
* **Landlord** (Add room): search an area (e.g. "Thamel"), tap the map, drag the pin, or press *Use my location*. The address and city are filled in automatically. A pin is required, so every room is findable on the map.
* **Room seeker** (Find a room): type an area or landmark, choose a popular area chip, press **Near me**, or on the map press **Search this area**. Results are limited to a distance (1-50 km), sorted nearest first, and show "x km away". It combines with price category, filters and the map view.
* How it works: the server exposes `/api/geo/search/` and `/api/geo/reverse/`. Popular localities (about 55 places in Nepal) are answered instantly from a built-in list; other places go to OpenStreetMap Nominatim, cached, rate-limited and sent with a proper User-Agent. If Nominatim is unreachable the app still works with the built-in list and by tapping the map. Set `GBMS_GEO_CONTACT` to your email in production.

## Payments
| Mode | When | What happens |
|---|---|---|
| **Test gateway** | Development (`GBMS_ENV=development`) | A built-in fake gateway: the whole flow (pay, fail, cancel, receipt, notifications) works with no keys. Clearly marked "TEST MODE". |
| **eSewa (ePay v2)** | Landlord enters merchant code + secret in *Payments > Payment settings* (or sandbox default `EPAYTEST`) | Signed form, signature-verified callback, status API double-check. |
| **Khalti (ePayment v2)** | Landlord enters their Khalti secret key (or `GBMS_KHALTI_SECRET`) | Initiate, redirect, lookup API confirms the payment. |
| **Manual** | Always | Landlord shows eSewa/Khalti ID or bank details; tenant taps *I have paid*; landlord records it. |

Keys are stored encrypted. Money goes to the landlord's own merchant account. Tenants can pay full or part of a bill (min Rs. 10). On success: bill updated, receipt created, landlord notified. Abandoned payments are re-checked automatically (`python manage.py verify_payments`). Receipts print / save as PDF; landlords can export Payments and Bills CSV.
Go live: `GBMS_ENV=production`, `GBMS_PAY_MODE=live`, `GBMS_SITE_URL=https://your-domain`, `GBMS_SECRET_KEY=...` (see `.env.example`). Real eSewa/Khalti sandbox calls need internet access from your server.

## Roles and flow
* **Landlord**: dashboard (to-do list, rent collected, occupancy), rooms with photos and pin, status (Available / Discuss / Booked / Fixed), applications, tenants (rent, due day, electricity metered/fixed/included, internet, water, extra charges), bills, payments, complaints, chat.
* **Room seeker**: nearby/map search, saved rooms, apply (and delete the application), in-app chat, call button.
* **Tenant**: link a room with the landlord's room code; monthly bills with reminders, online payment, receipts, one-tap complaints, chat.
* **Fixed** rooms cannot be applied to or messaged by anyone else. Accepting an application marks a room Booked; adding the tenant marks it Fixed; ending the tenancy makes it Available.
* Bills are generated on each tenant's due day and the tenant is notified immediately (live toast + email); 3-day heads-up and daily overdue reminders. Also schedule `python manage.py run_billing` daily.

## Security
CSRF everywhere, POST-only destructive actions, ownership checks on every object, role walls, login lockout, strong passwords, email verification, safe redirects, validated image uploads with random names, Content-Security-Policy and other headers (no external scripts), `no-store` on logged-in pages, WebSocket auth + origin check + flood limit, encrypted merchant keys, HMAC/lookup-verified payments, CSV formula-injection protection, HTTPS/HSTS/secure cookies in production.

## Tests
`python manage.py test pyapp` runs 78 tests (auth, permissions, rooms, location search, billing, eSewa/Khalti with mocked gateways, test gateway, complaints, realtime chat, exports, English/Nepali catalogue, language switch, per-recipient notification language).

## Folder structure
```
main/
├── locale/
│   └── ne/
│       └── LC_MESSAGES/
│           ├── django.mo
│           └── django.po
├── pyapp/
│   ├── core/
│   │   ├── __init__.py
│   │   ├── auth_backends.py
│   │   ├── context_processors.py
│   │   ├── crypto.py
│   │   ├── i18n.py
│   │   ├── middleware.py
│   │   ├── permissions.py
│   │   ├── signals.py
│   │   ├── uploads.py
│   │   └── validators.py
│   ├── forms/
│   │   ├── __init__.py
│   │   ├── accounts.py
│   │   ├── base.py
│   │   ├── billing.py
│   │   ├── complaints.py
│   │   ├── payments.py
│   │   ├── rentals.py
│   │   └── rooms.py
│   ├── management/
│   │   ├── commands/
│   │   │   ├── __init__.py
│   │   │   ├── run_billing.py
│   │   │   ├── seed_demo.py
│   │   │   └── verify_payments.py
│   │   └── __init__.py
│   ├── migrations/  (0001_initial.py)
│   ├── models/
│   │   ├── __init__.py
│   │   ├── accounts.py
│   │   ├── billing.py
│   │   ├── chat.py
│   │   ├── complaints.py
│   │   ├── notifications.py
│   │   ├── payments.py
│   │   ├── rentals.py
│   │   └── rooms.py
│   ├── realtime/
│   │   ├── __init__.py
│   │   ├── consumers.py
│   │   └── routing.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── billing.py
│   │   ├── gateways.py
│   │   ├── geo.py
│   │   ├── notifications.py
│   │   └── payments.py
│   ├── templatetags/
│   │   ├── __init__.py
│   │   └── gbms_tags.py
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── test_flows.py
│   │   ├── test_geo_demo.py
│   │   ├── test_i18n_theme.py
│   │   └── test_payments.py
│   ├── views/
│   │   ├── __init__.py
│   │   ├── applications.py
│   │   ├── auth.py
│   │   ├── billing.py
│   │   ├── chat.py
│   │   ├── complaints.py
│   │   ├── dashboard.py
│   │   ├── errors.py
│   │   ├── geo.py
│   │   ├── i18n.py
│   │   ├── notifications.py
│   │   ├── payments.py
│   │   ├── profile.py
│   │   ├── rooms.py
│   │   └── tenancy.py
│   ├── __init__.py
│   ├── admin.py
│   ├── apps.py
│   └── urls.py
├── pyproject/
│   ├── __init__.py
│   ├── asgi.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── static/
│   ├── css/
│   │   ├── base.css
│   │   ├── components.css
│   │   ├── layout.css
│   │   ├── pages.css
│   │   └── tokens.css
│   └── js/
│       ├── app.js
│       ├── autosubmit.js
│       ├── chat.js
│       ├── complaint.js
│       ├── geo.js
│       ├── map.js
│       ├── nearby.js
│       ├── notify.js
│       └── theme.js
├── templates/
│   ├── applications/  (2 files)
│   ├── auth/  (9 files)
│   ├── billing/  (2 files)
│   ├── chat/  (2 files)
│   ├── complaints/  (2 files)
│   ├── dashboard/  (3 files)
│   ├── errors/  (3 files)
│   ├── notifications/  (1 files)
│   ├── partials/  (10 files)
│   ├── payments/  (5 files)
│   ├── profile/  (2 files)
│   ├── rooms/  (6 files)
│   ├── tenancy/  (5 files)
│   ├── base.html
│   ├── base_bare.html
│   └── landing.html
├── tools/
│   └── build_locale.py
├── .env.example
├── .gitignore
├── manage.py
└── requirements.txt
```
`static/vendor/` holds Bootstrap Icons and Leaflet (copied from npm, MIT / BSD licences included).

Also: **locale/** translations · **tools/** locale builder.

Where to look: **models/** data (one file per feature) · **forms/** validation · **views/** pages · **services/** business logic (billing, payments, gateways, geo, notifications) · **core/** permissions, middleware, security helpers · **realtime/** WebSocket consumers · **templates/** HTML per feature · **static/css** tokens, base, layout, components, pages · **static/js** one file per feature.
