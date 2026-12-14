from collections import Counter
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from corptools.models import TypePrice
from eve_sde.models import ItemType
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from eos_wrapped import review as reviews
from eos_wrapped.models import Share, SnapshotMonth, Stat, ZkillCharacter, ZkillRun
from eos_wrapped.tasks import LOCK_KEY
from eos_wrapped.tests.test_snapshot import SnapshotTestCase, create_character, create_main


def add_stat(user, metric, value, character_id=1, year=2026, month=5, item_id=0, item_name=""):
    Stat.objects.create(
        user=user,
        year=year,
        month=month,
        character_id=character_id,
        character_name=f"Character {character_id}",
        metric=metric,
        item_id=item_id,
        item_name=item_name,
        value=value,
    )


def figures(page, key):
    return next([value for _, value, _ in entry["figures"]] for entry in page["cards"] if entry["card"].key == key)


class ReviewTestCase(TestCase):
    def setUp(self):
        self.user, _ = create_main("pilot", 1)
        self.other, _ = create_main("other", 2)
        permission = Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped")
        for user in (self.user, self.other):
            user.user_permissions.add(permission)
        self.client.force_login(self.user)

    def review_url(self, user):
        return reverse("eos_wrapped:review", args=[2026, user.pk])


class AccessTest(ReviewTestCase):
    def test_without_permission_no_page(self):
        nobody, _ = create_main("nobody", 3)
        self.client.force_login(nobody)
        self.assertEqual(self.client.get(self.review_url(nobody)).status_code, 302)

    def test_own_page_breaks_down_per_character(self):
        create_character(self.user, 11)
        add_stat(self.user, "isk_earned", 100, item_name="bounty_prizes")
        add_stat(self.user, "isk_earned", 50, character_id=11, item_name="bounty_prizes")
        response = self.client.get(self.review_url(self.user))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "150 ISK")
        self.assertContains(response, "Character 11")
        self.assertContains(response, "Share with everyone in Auth")

    def test_empty_categories_hidden_until_asked_for(self):
        add_stat(self.user, "isk_earned", 100, item_name="bounty_prizes")
        response = self.client.get(self.review_url(self.user))
        self.assertContains(response, "ISK earned")
        self.assertNotContains(response, "Missions and daily goals")
        self.assertContains(response, "Show 11 empty categories")
        response = self.client.get(self.review_url(self.user), {"empty": "1"})
        self.assertContains(response, "Missions and daily goals")
        self.assertContains(response, "Hide empty categories")

    def test_unshared_page_of_someone_else_is_404(self):
        add_stat(self.other, "isk_earned", 100)
        self.assertEqual(self.client.get(self.review_url(self.other)).status_code, 404)

    def test_shared_page_shows_sums_but_no_characters(self):
        add_stat(self.other, "isk_earned", 100, character_id=2)
        add_stat(self.other, "isk_earned", 50, character_id=77)
        Share.objects.create(user=self.other, year=2026)
        response = self.client.get(self.review_url(self.other))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "150 ISK")
        self.assertNotContains(response, "Character 77")
        self.assertNotContains(response, "Per character")
        self.assertNotContains(response, "Share with everyone in Auth")

    def test_sharing_one_year_does_not_open_another(self):
        Share.objects.create(user=self.other, year=2025)
        self.assertEqual(self.client.get(self.review_url(self.other)).status_code, 404)


class ShareTest(ReviewTestCase):
    def test_post_toggles(self):
        url = reverse("eos_wrapped:share", args=[2026])
        self.client.post(url)
        self.assertTrue(Share.objects.filter(user=self.user, year=2026).exists())
        self.client.post(url)
        self.assertFalse(Share.objects.filter(user=self.user, year=2026).exists())

    def test_get_changes_nothing(self):
        response = self.client.get(reverse("eos_wrapped:share", args=[2026]))
        self.assertEqual(response.status_code, 405)
        self.assertFalse(Share.objects.exists())


class FigureTest(ReviewTestCase):
    def test_mining_at_todays_price_and_volume(self):
        ItemType.objects.create(id=1230, name="Veldspar", volume=0.1)
        ItemType.objects.create(id=1228, name="Scordite", volume=0.15)
        TypePrice.objects.create(item_id=1230, price=Decimal("12.5"))
        add_stat(self.user, "mining", 1000, item_id=1230, item_name="Veldspar")
        add_stat(self.user, "mining", 1000, month=6, item_id=1230, item_name="Veldspar")
        add_stat(self.user, "mining", 200, item_id=1228, item_name="Scordite")
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "mining"), [25000, 230])
        self.assertEqual(page["unpriced"], ["Scordite"])

    def test_skill_gain_from_the_last_total_before_the_year(self):
        add_stat(self.user, "skill_points", 900, year=2025, month=11)
        add_stat(self.user, "skill_points", 1000, year=2025, month=12)
        add_stat(self.user, "skill_points", 1500, month=6)
        add_stat(self.user, "skill_points", 2000, month=12)
        add_stat(self.user, "skill_points", 9999, year=2027, month=1)
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "skills"), [1000])
        self.assertIsNone(page["skills_since"])

    def test_skill_gain_without_a_total_before_the_year(self):
        add_stat(self.user, "skill_points", 1200, month=3)
        add_stat(self.user, "skill_points", 1700, month=11)
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "skills"), [500])
        self.assertEqual(page["skills_since"], date(2026, 3, 1))

    def test_trade_reads_one_ref_type(self):
        add_stat(self.user, "isk_earned", 300, item_name="market_transaction")
        add_stat(self.user, "isk_earned", 50, item_name="bounty_prizes")
        self.assertEqual(figures(reviews.page(self.user, 2026, own=True), "trade")[0], 300)

    def test_favourite_time_is_the_largest_slot(self):
        # Tuesday 01:00 (24 + 1) beats Monday 00:00
        favourite = reviews.favourite_time(Counter({(25, ""): 3, (0, ""): 1}))
        self.assertEqual((str(favourite["weekday"]), favourite["hour"]), ("Tuesday", 1))
        self.assertIsNone(reviews.favourite_time(Counter()))

    def test_no_breakdown_for_others(self):
        add_stat(self.user, "isk_earned", 100)
        self.assertNotIn("characters", reviews.page(self.user, 2026, own=False)["cards"][0])


class RankingTest(ReviewTestCase):
    def test_lists_only_shared_players_best_first(self):
        third, _ = create_main("third", 3)
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.other, "isk_earned", 500, character_id=2)
        add_stat(third, "isk_earned", 300, character_id=3)
        Share.objects.create(user=self.user, year=2026)
        Share.objects.create(user=third, year=2026)
        figure, rows = reviews.ranking(2026)[0]
        self.assertEqual(figure.metric, "isk_earned")
        self.assertEqual([(name, value) for _, name, value in rows], [("Character 3", 300), ("Character 1", 100)])

    def test_page_renders(self):
        Share.objects.create(user=self.user, year=2026)
        add_stat(self.user, "pvp_kills", 7)
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Character 1")


# the page reads the fetch lock from the cache, which is the dev instance's Redis
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class StatusTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for codename in ("basic_access", "view_status"):
            self.user.user_permissions.add(
                Permission.objects.get(codename=codename, content_type__app_label="eos_wrapped")
            )
        self.client.force_login(self.user)
        create_character(self.user, 3)
        create_character(self.user, 5)

    def page(self):
        response = self.client.get(reverse("eos_wrapped:status"))
        self.assertEqual(response.status_code, 200)
        return response

    def start_run(self, **fields):
        run = ZkillRun.objects.create(**fields)
        started = timezone.now() - timedelta(hours=1)
        ZkillRun.objects.filter(pk=run.pk).update(started_at=started)
        run.refresh_from_db()
        return run

    def test_needs_its_own_permission(self):
        reader, _ = create_main("reader", 7)
        reader.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
        self.client.force_login(reader)

        self.assertEqual(self.client.get(reverse("eos_wrapped:status")).status_code, 302)
        self.assertNotContains(
            self.client.get(reverse("eos_wrapped:review", args=[2026, reader.pk])), reverse("eos_wrapped:status")
        )

    def test_navbar_links_the_page_with_the_permission(self):
        response = self.client.get(reverse("eos_wrapped:review", args=[2026, self.user.pk]))

        self.assertContains(response, reverse("eos_wrapped:status"))

    def test_up_to_date_means_fetched_since_the_latest_run_started(self):
        run = self.start_run(finished_at=timezone.now(), result=ZkillRun.DONE)
        ZkillCharacter.objects.create(character_id=1, fetched_at=run.started_at + timedelta(minutes=1))
        ZkillCharacter.objects.create(character_id=5, fetched_at=run.started_at - timedelta(days=1))

        response = self.page()

        self.assertEqual((response.context["up_to_date"], response.context["missing_count"]), (1, 2))
        self.assertEqual(list(response.context["missing"]), ["Character 3", "Character 5"])
        self.assertContains(response, "Finished")

    def test_without_a_run_every_character_is_missing(self):
        ZkillCharacter.objects.create(character_id=1, fetched_at=timezone.now())

        response = self.page()

        self.assertEqual(response.context["missing_count"], 3)
        self.assertContains(response, "No run yet.")

    def test_a_running_chain_shows_its_position(self):
        self.start_run(position=3)
        cache.add(LOCK_KEY, "lock")

        response = self.page()

        self.assertContains(response, "2 of 3 characters")

    def test_a_paused_chain_shows_until_when(self):
        self.start_run(paused_until=datetime(2026, 12, 14, 13, 45, tzinfo=dt_timezone.utc))
        cache.add(LOCK_KEY, "lock")

        self.assertContains(self.page(), "until 13:45")

    def test_an_unfinished_run_without_its_lock_was_aborted(self):
        # a worker restart killed the chain: finished_at never got set
        self.start_run(position=3)

        self.assertContains(self.page(), "Aborted")

    def test_lists_the_last_errors_with_the_character_name(self):
        ZkillCharacter.objects.create(character_id=3, failed_at=timezone.now(), error="Read timed out.")
        ZkillCharacter.objects.create(character_id=5, fetched_at=timezone.now())

        response = self.page()

        self.assertEqual([(name, f.error) for name, f in response.context["failures"]], [("Character 3", "Read timed out.")])

    def test_shows_built_and_missing_months(self):
        SnapshotMonth.objects.create(year=2026, month=5, rows=1234)

        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2026, 6, 2, tzinfo=dt_timezone.utc)):
            response = self.page()

        self.assertEqual(
            [(year, month, bool(built)) for year, month, built in response.context["snapshots"]],
            [(2025, 12, False), (2026, 1, False), (2026, 2, False), (2026, 3, False), (2026, 4, False), (2026, 5, True), (2026, 6, False)],
        )
        self.assertContains(response, "1,234")
        self.assertContains(response, "Not built")
