from django.core.management.base import BaseCommand
from django.utils import timezone

from eos_wrapped.snapshot import build_month


class Command(BaseCommand):
    help = "Build the snapshots of one year: December of the year before, then every month up to the running one."

    def add_arguments(self, parser):
        parser.add_argument("year", type=int)

    def handle(self, *args, year, **options):
        today = timezone.now().date()
        # the December before gives the skill total the year's gain is measured from
        for month_year, month in [(year - 1, 12)] + [(year, month) for month in range(1, 13)]:
            if (month_year, month) > (today.year, today.month):
                break
            count = build_month(month_year, month)
            self.stdout.write(f"{month_year}-{month:02d}: {count} stats")
