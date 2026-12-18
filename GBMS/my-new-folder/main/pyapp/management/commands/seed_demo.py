import io
import random
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image, ImageDraw

from pyapp.models import Complaint, Conversation, Message, Profile, Room, RoomImage, Tenancy
from pyapp.services.billing import run_billing_cycle

PASSWORD = "Demo@12345"
PALETTES = [((253, 230, 200), (255, 190, 130), (36, 99, 112)), ((200, 230, 245), (150, 200, 235), (70, 90, 140)),
            ((220, 240, 215), (170, 215, 160), (90, 110, 80)), ((245, 215, 225), (235, 170, 190), (130, 70, 100)),
            ((225, 225, 245), (180, 180, 235), (80, 80, 140))]


def house_image(seed, w=960, h=720):
    """A pleasant placeholder illustration (demo data only)."""
    rnd = random.Random(seed)
    sky, ground, wall = PALETTES[seed % len(PALETTES)]
    im = Image.new("RGB", (w, h), sky)
    d = ImageDraw.Draw(im)
    for y in range(h):  # sky gradient
        t = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(sky[i] * (1 - t * .25) + 255 * t * .25) for i in range(3)))
    d.rectangle([0, int(h * .72), w, h], fill=ground)
    bx, by, bw, bh = int(w * .22), int(h * .34), int(w * .56), int(h * .4)
    d.rectangle([bx, by, bx + bw, by + bh], fill=wall)
    d.polygon([(bx - 24, by), (bx + bw // 2, by - int(h * .2)), (bx + bw + 24, by)], fill=tuple(max(c - 40, 0) for c in wall))
    d.rectangle([bx + bw // 2 - 36, by + bh - 150, bx + bw // 2 + 36, by + bh], fill=(250, 245, 235))
    for i in range(rnd.choice([2, 3])):
        wx = bx + 40 + i * (bw // 3)
        d.rectangle([wx, by + 50, wx + 70, by + 120], fill=(255, 245, 200))
        d.line([(wx + 35, by + 50), (wx + 35, by + 120)], fill=wall, width=3)
    d.ellipse([w - 170, 50, w - 90, 130], fill=(255, 238, 180))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82)
    return ContentFile(out.getvalue(), name=f"demo{seed}.jpg")


def mk(email, name, role, phone):
    first, _, last = name.partition(" ")
    u, created = User.objects.get_or_create(username=email, defaults={"email": email, "first_name": first, "last_name": last})
    if created:
        u.set_password(PASSWORD)
        u.save()
    Profile.objects.get_or_create(user=u, defaults={"role": role, "phone": phone, "email_verified": True})
    return u


ROOMS = [
    ("Sunny single room, Koteshwor", 6500, "Koteshwor Chowk, Kathmandu", 27.6779, 85.3496, "room"),
    ("2BHK flat near Baneshwor", 18000, "New Baneshwor, Kathmandu", 27.6915, 85.3420, "flat"),
    ("Budget room for students, Kirtipur", 4500, "Kirtipur, Kathmandu", 27.6783, 85.2788, "room"),
    ("Family house, Jawalakhel", 32000, "Jawalakhel, Lalitpur", 27.6710, 85.3150, "house"),
    ("Cozy room near Boudha Stupa", 7500, "Boudha, Kathmandu", 27.7215, 85.3620, "room"),
    ("Modern studio, Thamel", 14000, "Thamel, Kathmandu", 27.7154, 85.3123, "flat"),
    ("Quiet room, Chabahil", 5500, "Chabahil, Kathmandu", 27.7180, 85.3460, "room"),
    ("Spacious 3BHK, Maharajgunj", 28000, "Maharajgunj, Kathmandu", 27.7385, 85.3300, "flat"),
    ("Hostel bed, Balkhu", 3500, "Balkhu, Kathmandu", 27.6840, 85.2970, "hostel"),
    ("Lakeside room, Pokhara", 9000, "Lakeside, Pokhara", 28.2096, 83.9590, "room"),
]


class Command(BaseCommand):
    help = "Create demo users, rooms with photos (Kathmandu Valley + Pokhara), a tenancy, bills and a complaint."

    def handle(self, *args, **opts):
        ll = mk("landlord@demo.com", "Ram Shrestha", "landlord", "9800000001")
        tn = mk("tenant@demo.com", "Sita Karki", "tenant", "9800000002")
        mk("seeker@demo.com", "Hari Gurung", "roomseeker", "9800000003")
        rooms = []
        for i, (title, price, addr, lat, lng, typ) in enumerate(ROOMS):
            r, created = Room.objects.get_or_create(
                landlord=ll, title=title,
                defaults=dict(description="Clean, airy and well connected. Water and sunlight available, close to shops and public transport. "
                                          "Contact for a viewing.", price=price, address=addr, city=addr.split(", ")[-1], latitude=lat,
                              longitude=lng, room_type=typ, wifi=price > 6000, water_24h=True, deposit=price, floor="2nd",
                              furnished=price > 12000, parking=price > 15000, bedrooms=2 if price > 15000 else 1,
                              bathrooms=2 if price > 25000 else 1))
            if created:
                for k in range(2):
                    RoomImage.objects.create(room=r, image=house_image(i * 2 + k), is_cover=k == 0)
            rooms.append(r)
        if not Tenancy.objects.filter(tenant=tn).exists():
            t = Tenancy.objects.create(
                room=rooms[0], tenant=tn, start_date=date.today() - timedelta(days=75), monthly_rent=6500,
                due_day=1, electricity_mode="metered", electricity_rate=12, internet_fee=800, water_fee=300)
            rooms[0].status = Room.FIXED
            rooms[0].save()
            conv, _ = Conversation.objects.get_or_create(room=rooms[0], renter=tn, landlord=ll)
            Message.objects.create(conversation=conv, sender=tn, body="Namaste! Paani ko pressure kam chha.")
            Complaint.objects.create(tenancy=t, category="water_leak", description="Bathroom tap is leaking.", urgent=True)
        Room.objects.filter(pk=rooms[1].pk).update(status="discuss")
        Room.objects.filter(pk=rooms[7].pk).update(status="booked")
        run_billing_cycle()
        self.stdout.write(self.style.SUCCESS(
            f"Demo ready. Logins (password {PASSWORD}): landlord@demo.com, tenant@demo.com, seeker@demo.com"))
