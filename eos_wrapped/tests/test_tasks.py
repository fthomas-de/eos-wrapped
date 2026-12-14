from datetime import datetime, timezone
from unittest import mock

import requests

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from eos_wrapped.tasks import LOCK_KEY, build_snapshot, fetch_zkill
from eos_wrapped.tests.test_snapshot import OTHER_ALLIANCE_ID, SnapshotTestCase, create_character, create_main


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


@mock.patch("eos_wrapped.tasks.BATCH_SIZE", 2)
@mock.patch("eos_wrapped.tasks.fetch_zkill.delay")
@mock.patch("eos_wrapped.tasks.fetch_character")
# the lock lives in the cache, which is the dev instance's Redis: a test must
# neither block nor release the instance's own run
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class FetchZkillTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        # the main is character 1; an alt outside the alliance counts too
        create_character(self.user, 3, OTHER_ALLIANCE_ID)
        create_character(self.user, 5)
        create_main("outsider", 4, OTHER_ALLIANCE_ID)

    def test_fetches_one_batch_and_queues_the_next(self, fetch_character, delay):
        fetch_zkill()

        self.assertEqual([c.args for c in fetch_character.call_args_list], [(1,), (3,)])
        delay.assert_called_once_with(3)

    def test_the_last_batch_queues_nothing(self, fetch_character, delay):
        fetch_zkill(3)

        self.assertEqual([c.args for c in fetch_character.call_args_list], [(5,)])
        delay.assert_not_called()

    def test_skips_a_character_zkillboard_cannot_answer(self, fetch_character, delay):
        fetch_character.side_effect = [requests.HTTPError(), None]

        fetch_zkill()

        self.assertEqual([c.args for c in fetch_character.call_args_list], [(1,), (3,)])
        delay.assert_called_once_with(3)

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_stops_the_chain_when_zkillboard_fails_in_a_row(self, fetch_character, delay):
        fetch_character.side_effect = requests.ConnectionError()

        fetch_zkill()

        self.assertEqual(fetch_character.call_count, 2)
        delay.assert_not_called()

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_a_success_resets_the_failures(self, fetch_character, delay):
        fetch_character.side_effect = [requests.HTTPError(), None, requests.HTTPError()]

        # inside the test: the class patch of BATCH_SIZE would win over a method decorator
        with mock.patch("eos_wrapped.tasks.BATCH_SIZE", 3):
            fetch_zkill()

        self.assertEqual(fetch_character.call_count, 3)
        delay.assert_called_once_with(5)

    def test_a_second_start_does_nothing_while_a_chain_runs(self, fetch_character, delay):
        cache.add(LOCK_KEY, "lock")

        fetch_zkill()

        fetch_character.assert_not_called()
        delay.assert_not_called()

    def test_the_lock_is_kept_while_the_chain_goes_on(self, fetch_character, delay):
        fetch_zkill()

        self.assertIsNotNone(cache.get(LOCK_KEY))

    def test_a_running_chain_renews_its_lock(self, fetch_character, delay):
        # the lock ran out while the batch waited in the queue
        fetch_zkill(1)

        fetch_character.assert_called()
        self.assertIsNotNone(cache.get(LOCK_KEY))

    def test_the_last_batch_releases_the_lock(self, fetch_character, delay):
        cache.add(LOCK_KEY, "lock")

        fetch_zkill(3)

        self.assertIsNone(cache.get(LOCK_KEY))

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_stopping_after_failures_releases_the_lock(self, fetch_character, delay):
        fetch_character.side_effect = requests.ConnectionError()

        fetch_zkill()

        self.assertIsNone(cache.get(LOCK_KEY))
