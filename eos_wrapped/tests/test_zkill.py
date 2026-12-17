from datetime import datetime, timezone
from unittest import mock

import requests

from django.test import TestCase

from eos_wrapped.models import SnapshotMonth, ZkillKill
from eos_wrapped.zkill import fetch_character

ME = 1001
OTHER = 2002


def killmail(killmail_id, day, loss=False, value=1000.4, solo=False):
    me = {"character_id": ME, "ship_type_id": 587, "weapon_type_id": 2873}
    other = {"character_id": OTHER, "corporation_id": 3003, "alliance_id": 4004, "ship_type_id": 670}
    return {
        "killmail_id": killmail_id,
        "killmail_time": f"2026-{day}T12:00:00Z",
        "victim": me if loss else other,
        "attackers": [other if loss else me],
        "zkb": {"hash": f"hash{killmail_id}", "totalValue": value, "solo": solo},
    }


def response(status=200, data=(), headers=None):
    return mock.Mock(status_code=status, headers=headers or {}, json=lambda: list(data), raise_for_status=mock.Mock())


def stored():
    return list(
        ZkillKill.objects.order_by("killmail_id").values_list(
            "killmail_id", "is_loss", "value", "ship_type_id", "weapon_type_id", "victim_ship_type_id"
        )
    )


@mock.patch("eos_wrapped.zkill.sleep")
@mock.patch("eos_wrapped.zkill.requests.get")
class FetchCharacterTest(TestCase):
    def test_stores_own_ship_and_weapon_and_the_victim_ship_and_losses_without_weapon(self, get, sleep):
        get.return_value = response(data=[killmail(2, "05-02"), killmail(1, "05-01", loss=True)])

        fetch_character(ME)

        self.assertEqual(stored(), [(1, True, 1000, 587, None, 587), (2, False, 1000, 587, 2873, 670)])

    def test_stores_zkillboards_solo_verdict(self, get, sleep):
        without = killmail(1, "05-01")
        del without["zkb"]["solo"]
        get.return_value = response(data=[killmail(3, "05-03", solo=True), killmail(2, "05-02"), without])

        fetch_character(ME)

        self.assertEqual(dict(ZkillKill.objects.values_list("killmail_id", "solo")), {1: False, 2: False, 3: True})

    def test_stores_the_victim_and_0_for_what_the_killmail_does_not_name(self, get, sleep):
        structure = killmail(1, "05-01")
        structure["victim"] = {"corporation_id": 3003, "ship_type_id": 35832}
        get.return_value = response(data=[killmail(2, "05-02"), structure])

        fetch_character(ME)

        self.assertEqual(
            list(
                ZkillKill.objects.order_by("killmail_id").values_list(
                    "victim_character_id", "victim_corporation_id", "victim_alliance_id"
                )
            ),
            [(0, 3003, 0), (OTHER, 3003, 4004)],
        )

    @mock.patch("eos_wrapped.zkill.PAGE_SIZE", 2)
    def test_pages_until_a_page_is_not_full(self, get, sleep):
        get.side_effect = [
            response(data=[killmail(4, "05-04"), killmail(3, "05-03")]),
            response(data=[killmail(2, "05-02")]),
        ]

        fetch_character(ME)

        self.assertEqual([c.args[0].split("/")[-2] for c in get.call_args_list], ["1", "2"])
        self.assertEqual(len(stored()), 3)

    @mock.patch("eos_wrapped.zkill.PAGE_SIZE", 2)
    def test_stops_at_killmails_before_the_first_year(self, get, sleep):
        old = killmail(1, "05-01")
        old["killmail_time"] = "2025-12-31T23:59:59Z"
        get.return_value = response(data=[killmail(2, "05-02"), old])

        fetch_character(ME)

        self.assertEqual(get.call_count, 1)
        self.assertEqual([row[0] for row in stored()], [2])

    @mock.patch("eos_wrapped.zkill.PAGE_SIZE", 2)
    def test_looks_back_a_week_past_the_newest_stored_killmail(self, get, sleep):
        ZkillKill.objects.create(
            killmail_id=10, killmail_hash="h", character_id=ME, is_loss=False, value=1,
            killed_at=datetime(2026, 5, 20, tzinfo=timezone.utc), victim_ship_type_id=670, solo=False,
            victim_corporation_id=3003,
        )
        # 11 is new, 9 came in late within the week, 8 is older than a week
        get.side_effect = [
            response(data=[killmail(11, "05-21"), killmail(10, "05-20")]),
            response(data=[killmail(9, "05-14"), killmail(8, "05-12")]),
        ]

        fetch_character(ME)

        self.assertEqual(get.call_count, 2)
        self.assertEqual([row[0] for row in stored()], [9, 10, 11])

    @mock.patch("eos_wrapped.zkill.PAGE_SIZE", 2)
    def test_fetches_again_from_the_first_year_and_fills_in_what_is_missing(self, get, sleep):
        # stored before the victim was: it must not count as had, with or without the older columns
        ZkillKill.objects.create(
            killmail_id=11, killmail_hash="h", character_id=ME, is_loss=False, value=1000,
            killed_at=datetime(2026, 5, 21, tzinfo=timezone.utc), victim_ship_type_id=670, solo=True,
        )
        ZkillKill.objects.create(
            killmail_id=10, killmail_hash="h", character_id=ME, is_loss=False, value=1000,
            killed_at=datetime(2026, 5, 20, tzinfo=timezone.utc), ship_type_id=587, weapon_type_id=2873,
        )
        get.side_effect = [
            response(data=[killmail(11, "05-21", solo=True), killmail(10, "05-20")]),
            response(data=[killmail(9, "05-14"), killmail(8, "02-12")]),
            response(data=[]),
        ]

        fetch_character(ME)

        self.assertEqual(get.call_count, 3)
        self.assertEqual([(row[0], row[5]) for row in stored()], [(8, 670), (9, 670), (10, 670), (11, 670)])
        self.assertEqual(
            dict(ZkillKill.objects.values_list("killmail_id", "solo")), {8: False, 9: False, 10: False, 11: True}
        )
        self.assertFalse(ZkillKill.objects.exclude(victim_corporation_id=3003).exists())

    def test_counts_new_and_completed_killmails_for_the_months_already_built(self, get, sleep):
        for month in (4, 5):
            SnapshotMonth.objects.create(year=2026, month=month, rows=1, late_kills=1)
        # stored before the victim was
        ZkillKill.objects.create(
            killmail_id=2, killmail_hash="h", character_id=ME, is_loss=False, value=1,
            killed_at=datetime(2026, 5, 2, tzinfo=timezone.utc),
        )
        # June is not built yet
        get.return_value = response(data=[killmail(4, "06-01"), killmail(3, "05-30"), killmail(2, "05-02"), killmail(1, "04-30")])

        fetch_character(ME)
        self.assertEqual(dict(SnapshotMonth.objects.values_list("month", "late_kills")), {4: 2, 5: 3})

        # the next night brings the last week again: nothing new
        fetch_character(ME)
        self.assertEqual(dict(SnapshotMonth.objects.values_list("month", "late_kills")), {4: 2, 5: 3})

    def test_waits_and_retries_once_when_rate_limited(self, get, sleep):
        get.side_effect = [response(429, headers={"Retry-After": "3"}), response(data=[killmail(1, "05-01")])]

        fetch_character(ME)

        self.assertIn(mock.call(3), sleep.call_args_list)
        self.assertEqual(len(stored()), 1)

    def test_waits_and_retries_once_without_an_answer(self, get, sleep):
        for error in (requests.ReadTimeout(), requests.ConnectionError(), requests.exceptions.ChunkedEncodingError()):
            with self.subTest(type(error).__name__):
                ZkillKill.objects.all().delete()
                sleep.reset_mock()
                get.side_effect = [error, response(data=[killmail(1, "05-01")])]

                fetch_character(ME)

                self.assertIn(mock.call(10), sleep.call_args_list)
                self.assertEqual(len(stored()), 1)

    def test_gives_up_after_the_second_try_without_an_answer(self, get, sleep):
        get.side_effect = requests.ReadTimeout()

        with self.assertRaises(requests.ReadTimeout):
            fetch_character(ME)

        self.assertEqual(get.call_count, 2)

    @mock.patch("eos_wrapped.zkill.PAGE_SIZE", 1)
    def test_stores_nothing_when_a_page_fails(self, get, sleep):
        failed = response(500)
        failed.raise_for_status.side_effect = requests.HTTPError()
        get.side_effect = [response(data=[killmail(2, "05-02")]), failed]

        with self.assertRaises(requests.HTTPError):
            fetch_character(ME)

        self.assertEqual(stored(), [])
