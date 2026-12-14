from datetime import datetime, timezone
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase


@mock.patch("eos_wrapped.management.commands.eos_wrapped_backfill.build_month", return_value=7)
class BackfillTest(SimpleTestCase):
    def run_at(self, now, build_month):
        out = StringIO()
        with mock.patch("eos_wrapped.management.commands.eos_wrapped_backfill.timezone.now", return_value=now):
            call_command("eos_wrapped_backfill", "2026", stdout=out)
        return [c.args for c in build_month.call_args_list], out.getvalue()

    def test_builds_the_december_before_and_every_month_of_a_past_year(self, build_month):
        months, _ = self.run_at(datetime(2027, 1, 2, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2025, 12)] + [(2026, month) for month in range(1, 13)])

    def test_stops_at_the_running_month(self, build_month):
        months, _ = self.run_at(datetime(2026, 3, 5, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2025, 12), (2026, 1), (2026, 2), (2026, 3)])

    def test_reports_every_month(self, build_month):
        _, out = self.run_at(datetime(2026, 1, 5, tzinfo=timezone.utc), build_month)

        self.assertEqual(out, "2025-12: 7 stats\n2026-01: 7 stats\n")
