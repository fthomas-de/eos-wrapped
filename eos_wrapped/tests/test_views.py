from collections import Counter
from datetime import date
from decimal import Decimal

from corptools.models import TypePrice
from eve_sde.models import ItemType
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from eos_wrapped import review as reviews
from eos_wrapped.models import Share, Stat
from eos_wrapped.tests.test_snapshot import create_character, create_main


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
