from datetime import date

from django.core.management.base import BaseCommand

from pyapp.services.billing import run_billing_cycle


class Command(BaseCommand):
    help = "Generate due monthly bills and send reminders. Schedule daily (cron / Task Scheduler)."

    def add_arguments(self, parser):
        parser.add_argument("--date", help="Pretend today is YYYY-MM-DD (testing)")

    def handle(self, *args, **opts):
        today = date.fromisoformat(opts["date"]) if opts.get("date") else None
        stats = run_billing_cycle(today)
        self.stdout.write(self.style.SUCCESS(f"Billing cycle done: {stats}"))
