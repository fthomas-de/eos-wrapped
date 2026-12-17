from datetime import datetime, timezone
from io import StringIO
from unittest import mock

from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings

from eos_wrapped.snapshot import SNAPSHOT_LOCK_KEY


# no database here
@mock.patch("eos_wrapped.snapshot.update_ore_prices", new=mock.Mock())
@mock.patch("eos_wrapped.snapshot.cache_ranking", new=mock.Mock())
@mock.patch("eos_wrapped.snapshot.build_month", return_value=7)
# the lock lives in the cache, which is the dev instance's Redis
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class BackfillTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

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

    def test_says_so_when_another_build_runs(self, build_month):
        cache.add(SNAPSHOT_LOCK_KEY, "lock")

        with self.assertRaises(CommandError):
            self.run_at(datetime(2026, 1, 5, tzinfo=timezone.utc), build_month)
        build_month.assert_not_called()
