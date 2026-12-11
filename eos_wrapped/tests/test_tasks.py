from datetime import datetime, timezone
from unittest import mock

from django.test import SimpleTestCase

from eos_wrapped.tasks import build_snapshot


@mock.patch("eos_wrapped.tasks.build_month", return_value=0)
class BuildSnapshotTest(SimpleTestCase):
    def run_at(self, now, build_month):
        with mock.patch("eos_wrapped.tasks.timezone.now", return_value=now):
            build_snapshot()
        return [c.args for c in build_month.call_args_list]

    def test_rebuilds_the_previous_and_the_running_month(self, build_month):
        months = self.run_at(datetime(2026, 5, 1, 0, 5, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2026, 4), (2026, 5)])

    def test_reaches_back_into_the_previous_year_in_january(self, build_month):
        months = self.run_at(datetime(2027, 1, 31, 23, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2026, 12), (2027, 1)])
