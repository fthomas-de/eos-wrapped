from datetime import datetime, timezone
from unittest import mock

import requests

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from eos_wrapped.models import ZkillCharacter, ZkillRun
from eos_wrapped.snapshot import SNAPSHOT_LOCK_KEY
from eos_wrapped.tasks import LOCK_KEY, MAX_PAUSES, build_snapshot, build_year, fetch_missing, fetch_zkill
from eos_wrapped.tests.test_snapshot import OTHER_ALLIANCE_ID, SnapshotTestCase, create_character, create_main


# no database here
@mock.patch("eos_wrapped.snapshot.update_ore_prices", new=mock.Mock())
@mock.patch("eos_wrapped.snapshot.cache_ranking", new=mock.Mock())
@mock.patch("eos_wrapped.snapshot.build_month", return_value=0)
# the lock lives in the cache, which is the dev instance's Redis
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class BuildSnapshotTest(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def run_at(self, now, build_month, task=build_snapshot):
        with mock.patch("eos_wrapped.tasks.timezone.now", return_value=now):
            task()
        return [c.args for c in build_month.call_args_list]

    def test_rebuilds_the_previous_and_the_running_month(self, build_month):
        months = self.run_at(datetime(2026, 5, 1, 0, 5, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2026, 4), (2026, 5)])

    def test_reaches_back_into_the_previous_year_in_january(self, build_month):
        months = self.run_at(datetime(2027, 1, 31, 23, tzinfo=timezone.utc), build_month)

        self.assertEqual(months, [(2026, 12), (2027, 1)])

    def test_a_build_renews_the_ranking_of_every_year_it_touched_after_the_last_month(self, build_month):
        calls = mock.Mock()
        calls.attach_mock(build_month, "build")
        with (
            mock.patch("eos_wrapped.snapshot.cache_ranking") as cache_ranking,
            mock.patch("eos_wrapped.snapshot.update_ore_prices") as update_ore_prices,
        ):
            calls.attach_mock(cache_ranking, "cache")
            # before the ranking, which is computed from them
            calls.attach_mock(update_ore_prices, "prices")
            self.run_at(datetime(2027, 1, 5, tzinfo=timezone.utc), build_month)
        self.assertEqual([call[0] for call in calls.mock_calls], ["build", "build", "prices", "cache", "cache"])
        self.assertCountEqual(cache_ranking.call_args_list, [mock.call(2026), mock.call(2027)])

    def test_build_year_takes_every_month_up_to_the_running_one(self, build_month):
        months = self.run_at(datetime(2026, 3, 5, tzinfo=timezone.utc), build_month, build_year)

        self.assertEqual(months, [(2025, 12), (2026, 1), (2026, 2), (2026, 3)])

    def test_no_second_build_while_one_runs(self, build_month):
        cache.add(SNAPSHOT_LOCK_KEY, "lock")

        for task in (build_snapshot, build_year):
            self.assertEqual(self.run_at(datetime(2026, 3, 5, tzinfo=timezone.utc), build_month, task), [])
        # the lock belongs to the other build
        self.assertIsNotNone(cache.get(SNAPSHOT_LOCK_KEY))

    def test_holds_the_lock_while_building_and_releases_it_after_an_error(self, build_month):
        def fail(*_args):
            self.assertIsNotNone(cache.get(SNAPSHOT_LOCK_KEY))
            raise ValueError

        build_month.side_effect = fail

        with self.assertRaises(ValueError):
            build_year()
        self.assertIsNone(cache.get(SNAPSHOT_LOCK_KEY))


@mock.patch("eos_wrapped.tasks.BATCH_SIZE", 2)
@mock.patch("eos_wrapped.tasks.fetch_zkill.apply_async")
@mock.patch("eos_wrapped.tasks.fetch_zkill.delay")
@mock.patch("eos_wrapped.tasks.fetch_character")
# the lock lives in the cache, which is the dev instance's Redis: a test must
# neither block nor release the instance's own run
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class FetchZkillTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        # it would reach the dev instance's worker
        patcher = mock.patch("eos_wrapped.tasks.fetch_missing.delay")
        self.queue_missing = patcher.start()
        self.addCleanup(patcher.stop)
        # the main is character 1; an alt outside the alliance counts too
        create_character(self.user, 3, OTHER_ALLIANCE_ID)
        create_character(self.user, 5)
        create_main("outsider", 4, OTHER_ALLIANCE_ID)

    def running(self, **fields):
        cache.add(LOCK_KEY, "lock")
        return ZkillRun.objects.create(**fields)

    def test_fetches_one_batch_and_queues_the_next(self, fetch_character, delay, apply_async):
        fetch_zkill()

        run = ZkillRun.objects.get()
        self.assertEqual([c.args for c in fetch_character.call_args_list], [(1,), (3,)])
        delay.assert_called_once_with(3, run.pk)
        self.assertEqual(run.position, 3)

    def test_the_last_batch_queues_nothing_and_finishes_the_run(self, fetch_character, delay, apply_async):
        run = self.running()

        fetch_zkill(3, run.pk)

        run.refresh_from_db()
        self.assertEqual([c.args for c in fetch_character.call_args_list], [(5,)])
        delay.assert_not_called()
        self.assertEqual((run.result, run.position), (ZkillRun.DONE, 5))
        self.assertIsNotNone(run.finished_at)

    def test_a_complete_run_tries_the_missing_characters_once_more(self, fetch_character, delay, apply_async):
        run = self.running()
        # it does nothing while the run holds the lock
        self.queue_missing.side_effect = lambda: self.assertIsNone(cache.get(LOCK_KEY))

        fetch_zkill(0, run.pk)
        self.queue_missing.assert_not_called()

        fetch_zkill(3, run.pk)
        self.queue_missing.assert_called_once_with()

    def test_every_character_renews_the_lock(self, fetch_character, delay, apply_async):
        # the lock runs out during each fetch
        held = []
        fetch_character.side_effect = lambda _id: (held.append(cache.get(LOCK_KEY)), cache.delete(LOCK_KEY))

        fetch_zkill()

        self.assertEqual(held, ["lock", "lock"])

    def test_skips_a_character_zkillboard_cannot_answer(self, fetch_character, delay, apply_async):
        fetch_character.side_effect = [requests.HTTPError(), None]

        fetch_zkill()

        self.assertEqual([c.args for c in fetch_character.call_args_list], [(1,), (3,)])
        delay.assert_called_once_with(3, ZkillRun.objects.get().pk)

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_a_success_resets_the_failures(self, fetch_character, delay, apply_async):
        fetch_character.side_effect = [requests.HTTPError(), None, requests.HTTPError()]

        # inside the test: the class patch of BATCH_SIZE would win over a method decorator
        with mock.patch("eos_wrapped.tasks.BATCH_SIZE", 3):
            fetch_zkill()

        self.assertEqual(fetch_character.call_count, 3)
        delay.assert_called_once_with(5, ZkillRun.objects.get().pk)

    def test_records_each_fetch_and_clears_an_error_on_success(self, fetch_character, delay, apply_async):
        ZkillCharacter.objects.create(character_id=1, failed_at=datetime.now(timezone.utc), error="old")
        fetch_character.side_effect = [None, requests.HTTPError("boom")]

        fetch_zkill()

        first, second = ZkillCharacter.objects.order_by("character_id")
        self.assertEqual((first.failed_at, first.error), (None, ""))
        self.assertIsNotNone(first.fetched_at)
        self.assertEqual((second.fetched_at, second.error), (None, "boom"))
        self.assertIsNotNone(second.failed_at)

    def test_a_second_start_does_nothing_while_a_chain_runs(self, fetch_character, delay, apply_async):
        cache.add(LOCK_KEY, "lock")

        fetch_zkill()

        fetch_character.assert_not_called()
        delay.assert_not_called()
        self.assertFalse(ZkillRun.objects.exists())

    def test_the_lock_is_kept_while_the_chain_goes_on(self, fetch_character, delay, apply_async):
        fetch_zkill()

        self.assertIsNotNone(cache.get(LOCK_KEY))

    def test_a_running_chain_renews_its_lock(self, fetch_character, delay, apply_async):
        run = ZkillRun.objects.create()
        # the lock ran out while the batch waited in the queue

        fetch_zkill(1, run.pk)

        fetch_character.assert_called()
        self.assertIsNotNone(cache.get(LOCK_KEY))

    def test_the_last_batch_releases_the_lock(self, fetch_character, delay, apply_async):
        run = self.running()

        fetch_zkill(3, run.pk)

        self.assertIsNone(cache.get(LOCK_KEY))

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_pauses_when_zkillboard_fails_in_a_row(self, fetch_character, delay, apply_async):
        fetch_character.side_effect = requests.ConnectionError()

        fetch_zkill()

        run = ZkillRun.objects.get()
        self.assertEqual(fetch_character.call_count, 2)
        delay.assert_not_called()
        apply_async.assert_called_once_with((0, run.pk), countdown=600)
        self.assertEqual((run.pauses, run.result), (1, ""))
        self.assertIsNotNone(run.paused_until)
        # the pause belongs to the run: no second chain may start meanwhile
        self.assertIsNotNone(cache.get(LOCK_KEY))

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_goes_on_after_the_pause_from_the_last_success(self, fetch_character, delay, apply_async):
        fetch_character.side_effect = [None, requests.ConnectionError(), requests.ConnectionError()]

        with mock.patch("eos_wrapped.tasks.BATCH_SIZE", 3):
            fetch_zkill()

        apply_async.assert_called_once_with((1, ZkillRun.objects.get().pk), countdown=600)

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 2)
    def test_gives_up_after_the_last_pause(self, fetch_character, delay, apply_async):
        run = self.running(pauses=MAX_PAUSES)
        fetch_character.side_effect = requests.ConnectionError()

        fetch_zkill(0, run.pk)

        run.refresh_from_db()
        apply_async.assert_not_called()
        self.assertEqual(run.result, ZkillRun.STOPPED)
        self.queue_missing.assert_not_called()
        self.assertIsNone(cache.get(LOCK_KEY))

    def test_an_answer_resets_the_pauses(self, fetch_character, delay, apply_async):
        run = self.running(pauses=3, paused_until=datetime.now(timezone.utc))

        fetch_zkill(0, run.pk)

        run.refresh_from_db()
        self.assertEqual(run.pauses, 0)
        self.assertIsNone(run.paused_until)

    def test_fetch_missing_takes_only_the_characters_the_latest_run_left_out(self, fetch_character, delay, apply_async):
        run = ZkillRun.objects.create(finished_at=datetime.now(timezone.utc), result=ZkillRun.DONE)
        ZkillCharacter.objects.create(character_id=1, fetched_at=datetime.now(timezone.utc))
        ZkillCharacter.objects.create(character_id=3, failed_at=datetime.now(timezone.utc), error="old")

        fetch_missing()

        self.assertEqual([c.args for c in fetch_character.call_args_list], [(3,), (5,)])
        self.assertEqual(ZkillCharacter.objects.filter(fetched_at__gte=run.started_at, error="").count(), 3)
        # it belongs to the latest run: a new one would make every character missing again
        self.assertEqual(ZkillRun.objects.get(), run)
        self.assertIsNone(cache.get(LOCK_KEY))

    @mock.patch("eos_wrapped.tasks.MAX_FAILURES", 1)
    def test_fetch_missing_tries_every_character_without_pausing(self, fetch_character, delay, apply_async):
        ZkillRun.objects.create()
        fetch_character.side_effect = requests.ConnectionError("boom")

        with mock.patch("eos_wrapped.tasks.BATCH_SIZE", 3):
            fetch_missing()

        self.assertEqual(fetch_character.call_count, 3)
        self.assertEqual(ZkillCharacter.objects.filter(error="boom").count(), 3)
        apply_async.assert_not_called()

    def test_fetch_missing_does_nothing_while_a_chain_runs(self, fetch_character, delay, apply_async):
        self.running()

        fetch_missing()

        fetch_character.assert_not_called()
        # the lock belongs to the chain
        self.assertIsNotNone(cache.get(LOCK_KEY))

    def test_fetch_missing_releases_the_lock_after_an_error(self, fetch_character, delay, apply_async):
        ZkillRun.objects.create()
        fetch_character.side_effect = ValueError

        with self.assertRaises(ValueError):
            fetch_missing()
        self.assertIsNone(cache.get(LOCK_KEY))
