from django.core.management.base import BaseCommand

from pyapp.services.payments import reconcile_pending


class Command(BaseCommand):
    help = "Re-check eSewa/Khalti payments that were started but never confirmed."

    def handle(self, *args, **opts):
        n = reconcile_pending(limit=200)
        self.stdout.write(self.style.SUCCESS(f"Reconciled {n} payment(s)."))
