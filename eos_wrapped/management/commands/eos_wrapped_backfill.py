from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from eos_wrapped.snapshot import build_months, year_months


class Command(BaseCommand):
    help = "Build the snapshots of one year: December of the year before, then every month up to the running one."

    def add_arguments(self, parser):
        parser.add_argument("year", type=int)

    def handle(self, *args, year, **options):
        months = year_months(year, timezone.now().date())
        built = 0
        for month_year, month, count in build_months(months):
            self.stdout.write(f"{month_year}-{month:02d}: {count} stats")
            built += 1
        if months and not built:
            raise CommandError("Another snapshot build is running, try again when it has finished.")
