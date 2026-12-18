import re
from collections import Counter
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest import mock

from aa_contacts.models import AllianceContact
from eve_sde.models import ItemGroup, ItemType
from kombu.exceptions import OperationalError
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from allianceauth.eveonline.models import EveAllianceInfo, EveCharacter
from allianceauth.hooks import get_hooks

from eos_wrapped import __version__
from eos_wrapped import review as reviews
from eos_wrapped.models import (
    SNAPSHOT_FORMAT,
    ActiveYear,
    OrePrice,
    PublicRanking,
    Share,
    SnapshotMonth,
    Stat,
    WrappedConfiguration,
    ZkillCharacter,
    ZkillKill,
    ZkillRun,
)
from eos_wrapped.snapshot import SNAPSHOT_LOCK_KEY
from eos_wrapped.tasks import LOCK_KEY
from eos_wrapped.templatetags.eos_wrapped import dotted
from eos_wrapped.tests.test_snapshot import OTHER_ALLIANCE_ID, SnapshotTestCase, create_character, create_main


def add_stat(user, metric, value, character_id=1, year=2026, month=5, item_id=0, item_name="", killmail_id=0):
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
        killmail_id=killmail_id,
    )


def create_viewer(username, character_id):
    user, _ = create_main(username, character_id)
    user.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
    return user


def figures(page, key):
    return next([value for _, value, *_rest in entry["figures"]] for entry in page["cards"] if entry["card"].key == key)


# the values of the ranking live in the cache, which is the dev instance's Redis
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class ReviewTestCase(SnapshotTestCase):
    def setUp(self):
        cache.clear()
        super().setUp()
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

    def test_empty_categories_start_hidden_behind_the_switch(self):
        # without any data there are no cards to switch
        self.assertNotContains(self.client.get(self.review_url(self.user)), "Hide empty categories")
        add_stat(self.user, "isk_earned", 100, item_name="bounty_prizes")
        response = self.client.get(self.review_url(self.user))
        self.assertContains(response, "Hide empty categories")
        self.assertContains(response, 'data-bs-target=".eos-wrapped-empty"', count=1)
        self.assertContains(response, '<div class="col collapse eos-wrapped-empty">', count=len(reviews.CARDS) - 1)
        cards = re.findall(r'<div class="(col[^"]*)">\s*<div class="card h-100">(.*?)</div>', response.content.decode(), re.S)
        hidden = {"ISK earned" in title: "collapse" in classes for classes, title in cards}
        self.assertEqual(hidden, {True: False, False: True})

    def test_sharing_label_stands_right_of_its_button(self):
        self.assertRegex(
            self.client.get(self.review_url(self.user)).content.decode(),
            r"(?s)Share with everyone in Auth</button>\s*<span[^>]*>Only you can see this page",
        )
        Share.objects.create(user=self.user, year=2026)
        self.assertRegex(
            self.client.get(self.review_url(self.user)).content.decode(),
            r"(?s)Stop sharing</button>\s*<span[^>]*>Shared",
        )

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


class LinkTest(ReviewTestCase):
    def test_index_leads_to_the_latest_active_year_not_the_running_one(self):
        ActiveYear.objects.create(year=2025)
        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2027, 1, 1, tzinfo=dt_timezone.utc)):
            response = self.client.get(reverse("eos_wrapped:index"))
        self.assertRedirects(response, self.review_url(self.user), fetch_redirect_response=False)

    def test_index_says_so_when_no_year_is_active(self):
        ActiveYear.objects.all().delete()
        response = self.client.get(reverse("eos_wrapped:index"), follow=True)
        self.assertRedirects(response, reverse("authentication:dashboard"))
        self.assertContains(response, "No year is active at the moment.")

    def test_year_link_leads_everyone_to_their_own_page_of_that_year(self):
        url = reverse("eos_wrapped:index_year", args=[2026])
        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2027, 1, 1, tzinfo=dt_timezone.utc)):
            for user in (self.user, self.other):
                self.client.force_login(user)
                self.assertRedirects(self.client.get(url), self.review_url(user), fetch_redirect_response=False)

    def test_story_parameter_survives_the_redirect(self):
        for url in (reverse("eos_wrapped:index_year", args=[2026]), reverse("eos_wrapped:index")):
            response = self.client.get(url, {"story": "1"})
            self.assertTrue(response.url.endswith(f"/user/{self.user.pk}/?story=1"), response.url)


class DashboardTest(ReviewTestCase):
    WIDGET = 'id="eos-wrapped-dashboard-story"'

    def dashboard(self):
        # only Alliance Auth's own widgets beside ours: other apps' need data of their own
        kept = ("allianceauth.", "eos_wrapped.")
        hooks = [hook for hook in get_hooks("dashboard_hook") if hook.__module__.startswith(kept)]
        with mock.patch("allianceauth.authentication.views.get_hooks", return_value=hooks):
            return self.client.get(reverse("authentication:dashboard"))

    def test_leads_to_the_story_above_every_other_widget(self):
        add_stat(self.user, "isk_earned", 100)
        response = self.dashboard()
        self.assertContains(response, 'href="/eos_wrapped/2026/?story=1"')
        self.assertContains(response, "eos_wrapped/banner-2026")
        self.assertIn("eos-wrapped-dashboard-story", next(view for view in response.context["views"] if view))

    def test_hidden_without_the_permission(self):
        nobody, _ = create_main("nobody", 3)
        add_stat(nobody, "isk_earned", 100, character_id=3)
        self.client.force_login(nobody)
        self.assertNotContains(self.dashboard(), self.WIDGET)

    def test_hidden_without_own_data_for_the_active_year(self):
        add_stat(self.other, "isk_earned", 100, character_id=2)
        add_stat(self.user, "isk_earned", 100, year=2025)
        self.assertNotContains(self.dashboard(), self.WIDGET)

    def test_hidden_while_no_year_is_active(self):
        add_stat(self.user, "isk_earned", 100)
        ActiveYear.objects.all().delete()
        self.assertNotContains(self.dashboard(), self.WIDGET)

    @mock.patch("eos_wrapped.views.finders.find", return_value=None)
    def test_a_year_without_its_picture_keeps_the_link(self, _find):
        add_stat(self.user, "isk_earned", 100)
        response = self.dashboard()
        self.assertContains(response, 'href="/eos_wrapped/2026/?story=1"')
        self.assertNotContains(response, "eos_wrapped/banner-")


class ActiveYearTest(ReviewTestCase):
    def answers(self, year):
        """The status codes of every page of a year, the shared one of someone else among them."""
        Share.objects.get_or_create(user=self.other, year=year)
        return [
            self.client.get(reverse("eos_wrapped:review", args=[year, self.user.pk])).status_code,
            self.client.get(reverse("eos_wrapped:review", args=[year, self.other.pk])).status_code,
            self.client.get(reverse("eos_wrapped:ranking", args=[year])).status_code,
            self.client.post(reverse("eos_wrapped:share", args=[year])).status_code,
        ]

    def test_a_year_opens_only_while_it_is_active(self):
        self.assertEqual(self.answers(2026), [200, 200, 200, 302])
        for year in (2025, 2027):
            self.assertEqual(self.answers(year), [404] * 4)
        self.assertFalse(Share.objects.filter(user=self.user).exclude(year=2026).exists())

        ActiveYear.objects.filter(year=2026).delete()
        self.assertEqual(self.answers(2026), [404] * 4)

    def test_the_status_permission_opens_an_inactive_year(self):
        self.user.user_permissions.add(
            Permission.objects.get(codename="view_status", content_type__app_label="eos_wrapped")
        )
        self.assertEqual(self.answers(2027), [200, 200, 200, 302])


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
        OrePrice.objects.create(type_id=1230, price=Decimal("12.5"))
        add_stat(self.user, "mining", 1000, item_id=1230, item_name="Veldspar")
        add_stat(self.user, "mining", 1000, month=6, item_id=1230, item_name="Veldspar")
        add_stat(self.user, "mining", 200, item_id=1228, item_name="Scordite")
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "mining"), [25000, 230])
        self.assertEqual(page["unpriced"], ["Scordite"])

    def test_net_worth_is_that_of_the_latest_month_not_the_sum_of_them(self):
        add_stat(self.user, "net_worth", 100, month=11, item_name="Ship")
        add_stat(self.user, "net_worth", 30, month=12, item_name="Ship")
        add_stat(self.user, "net_worth", 5, month=12, item_name="wallet")
        add_stat(self.user, "net_worth_items", 999, month=11, item_id=587, item_name="Rifter")
        add_stat(self.user, "net_worth_items", 30, month=12, item_id=587, item_name="Rifter")
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "net_worth"), [35])
        card = next(entry for entry in page["cards"] if entry["card"].key == "net_worth")
        self.assertEqual(card["tops"][0][2], [(0, "Ship", 30), (0, "Wallet", 5)])
        self.assertEqual(card["tops"][1][2], [(587, "Rifter", 30)])
        self.assertEqual(reviews.own_places(self.user.pk, 2026)["net_worth"], (1, 1, 35))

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

    def test_skill_gain_is_that_of_the_best_character(self):
        add_stat(self.user, "skill_points", 1000, year=2025, month=12)
        add_stat(self.user, "skill_points", 1700)
        # an alt without a total before the year: its note is not about the value shown
        add_stat(self.user, "skill_points", 100, character_id=11, month=3)
        add_stat(self.user, "skill_points", 400, character_id=11)
        page = reviews.page(self.user, 2026, own=True)
        self.assertEqual(figures(page, "skills"), [700])
        self.assertIsNone(page["skills_since"])
        characters = next(entry["characters"] for entry in page["cards"] if entry["card"].key == "skills")
        self.assertEqual(characters, [("Character 1", [700]), ("Character 11", [300])])
        self.assertEqual(reviews.own_places(self.user.pk, 2026)["skill_gain"], (1, 1, 700))
        # on the card and its slide
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertEqual(content.count('title="Single character"'), 2)

    def test_trade_reads_sales_and_purchases(self):
        add_stat(self.user, "isk_earned", 300, item_name="market_transaction")
        add_stat(self.user, "isk_earned", 50, item_name="bounty_prizes")
        add_stat(self.user, "market_bought", 200)
        self.assertEqual(figures(reviews.page(self.user, 2026, own=True), "trade")[:2], [300, 200])

    def test_favourite_time_is_the_largest_slot(self):
        # Tuesday 01:00 (24 + 1) beats Monday 00:00
        favourite = reviews.favourite_time(Counter({(25, ""): 3, (0, ""): 1}))
        self.assertEqual((str(favourite["weekday"]), favourite["hour"]), ("Tuesday", 1))
        self.assertIsNone(reviews.favourite_time(Counter()))

    def test_no_breakdown_for_others(self):
        add_stat(self.user, "isk_earned", 100)
        for own in (True, False):
            cards = reviews.page(self.user, 2026, own=own)["cards"]
            self.assertEqual(any("characters" in entry for entry in cards), own)


class HighlightsTest(ReviewTestCase):
    def highlights(self):
        return [
            (str(label), type_id, str(detail), value, str(unit))
            for label, type_id, detail, value, unit, *_ in reviews.page(self.user, 2026, True)["highlights"]
        ]

    def test_records_take_the_largest_month_and_the_streak_crosses_months(self):
        create_character(self.user, 11)
        for month, day in ((4, 29), (4, 30), (5, 1), (5, 2), (5, 10)):
            add_stat(self.user, "active_day", 1, month=month, item_id=day)
        add_stat(self.user, "active_hours", 5, month=4)
        add_stat(self.user, "active_hours", 7, month=5)
        add_stat(self.user, "pvp_biggest_kill", 900, month=4, item_id=24690, item_name="Vulture")
        add_stat(self.user, "pvp_biggest_kill", 500, month=5, item_id=24690, item_name="Vulture")
        add_stat(self.user, "market_biggest_sale", 300, item_name="Tritanium")
        add_stat(self.user, "market_biggest_sale", 800, character_id=11)
        # another year
        add_stat(self.user, "pvp_biggest_loss", 99, year=2025)

        self.assertEqual(
            self.highlights(),
            [
                ("Biggest kill", 24690, "Vulture", 900, "ISK"),
                ("Biggest sale", 0, "", 800, "ISK"),
                ("Most active month", 0, "May", 7, "hours"),
                ("Longest streak", 0, "", 4, "days"),
            ],
        )

    def test_a_tie_goes_to_the_earlier_month_and_one_day_is_singular(self):
        add_stat(self.user, "active_day", 1, month=9, item_id=3)
        add_stat(self.user, "active_hours", 1, month=9)
        add_stat(self.user, "active_hours", 1, month=2)

        self.assertEqual(
            self.highlights(), [("Most active month", 0, "February", 1, "hour"), ("Longest streak", 0, "", 1, "day")]
        )

    def test_every_record_stands_in_the_order_of_the_ranking(self):
        for metric in (*reviews.RECORDS, "active_hours"):
            add_stat(self.user, metric, 1, item_id=1)
        shown = [row[-1] for row in reviews.page(self.user, 2026, True)["highlights"]]
        ranking = [key for _title, _colour, keys in reviews.THEMES for key in keys]
        self.assertEqual(shown, [key for key in ranking if key in (*reviews.RECORDS, "active_hours")])

    def test_npc_records_with_their_day(self):
        add_stat(self.user, "npc_best_day", 9, month=4, item_id=10)
        add_stat(self.user, "npc_best_day", 12, month=5, item_id=20)
        add_stat(self.user, "npc_best_day", 12, month=5, item_id=3)
        add_stat(self.user, "npc_biggest_tick_kills", 1, month=5, item_id=7)
        add_stat(self.user, "npc_biggest_tick_isk", 900, character_id=11, month=6, item_id=1)

        self.assertEqual(
            self.highlights(),
            [
                ("Most NPCs in a day", 0, "2026-05-03", 12, "NPCs"),
                ("Most NPCs in one tick", 0, "2026-05-07", 1, "NPC"),
                ("Biggest bounty tick", 0, "2026-06-01", 900, "ISK"),
            ],
        )

    def test_the_ship_lost_most_adds_up_its_months(self):
        # the Cruor has the biggest month, the Ishtar the biggest year
        for month, value in ((3, 6), (5, 7)):
            add_stat(self.user, "pvp_lost_ships", value, month=month, item_id=12005, item_name="Ishtar")
        add_stat(self.user, "pvp_lost_ships", 10, month=4, item_id=17926, item_name="Cruor")
        add_stat(self.user, "pvp_lost_ships", 99, year=2025, item_id=17926, item_name="Cruor")

        self.assertEqual(self.highlights(), [("Most ships lost of one type", 12005, "Ishtar", 13, "")])

    def test_shown_as_a_card_and_a_slide_after_the_intro(self):
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.user, "pvp_biggest_kill", 900, item_id=24690, item_name="Vulture")

        response = self.client.get(self.review_url(self.user))

        self.assertContains(response, "Highlights", count=2)
        self.assertContains(response, "Vulture", count=2)
        # intro, highlights, ISK earned, end
        self.assertContains(response, 'class="carousel-item', count=4)

    def test_the_biggest_kill_and_loss_link_to_zkillboard(self):
        add_stat(self.user, "pvp_biggest_kill", 900, month=4, item_id=24690, item_name="Vulture", killmail_id=10)
        add_stat(self.user, "pvp_biggest_kill", 500, month=5, item_id=587, item_name="Rifter", killmail_id=11)
        add_stat(self.user, "pvp_biggest_loss", 60, item_id=587, item_name="Rifter", killmail_id=12)
        # built before the killmail was stored, or never from one
        add_stat(self.user, "market_biggest_sale", 800, item_name="Tritanium")
        # records alone count as a year without data
        add_stat(self.user, "isk_earned", 100)

        content = self.client.get(self.review_url(self.user)).content.decode()

        self.assertEqual(re.findall(r"zkillboard.com/kill/(\d+)/", content), ["10", "12"])


class RankingTest(ReviewTestCase):
    def cards(self):
        """{label: (rows without their place, public)} of the cards with rows or public."""
        return {
            str(label): ([row[1:] for row in rows], public)
            for _title, _colour, cards in reviews.ranking(2026, self.user.pk)
            for label, _icon, rows, public, _single in cards
            if rows or public
        }

    def test_every_category_stands_in_one_theme(self):
        keys = [key for _title, _colour, keys in reviews.THEMES for key in keys]
        self.assertEqual(sorted(keys), sorted(reviews.LABELS))

    def test_each_kind_of_job_ranks_the_runs_of_one_item(self):
        # many runs, but of no single item
        add_stat(self.user, "manufacturing_runs", 12, item_id=1)
        add_stat(self.user, "manufacturing_products", 5, item_id=587, item_name="Rifter")
        # the months and the alt's runs of the same item count together
        add_stat(self.user, "manufacturing_products", 4, month=6, item_id=603, item_name="Merlin")
        add_stat(self.user, "manufacturing_products", 3, character_id=11, item_id=603, item_name="Merlin")
        add_stat(self.other, "manufacturing_products", 8, character_id=2, item_id=587, item_name="Rifter")
        add_stat(self.user, "reaction_products", 2000, item_id=16670, item_name="Crystalline Carbonide")
        add_stat(self.user, "science_blueprints", 300, item_id=691, item_name="Rifter Blueprint")
        self.assertEqual(
            {label: [row[3:6] for row in rows] for label, (rows, _public) in self.cards().items()},
            {
                "Most manufacturing runs of one item": [(587, "Rifter", 8), (603, "Merlin", 7)],
                "Most reaction runs of one item": [(16670, "Crystalline Carbonide", 2000)],
                "Most research and copying runs of one blueprint": [(691, "Rifter Blueprint", 300)],
            },
        )
        # the image server answers 400 to "icon" for a blueprint
        content = self.client.get(reverse("eos_wrapped:ranking", args=[2026])).content.decode()
        self.assertIn("types/691/bp?size=32", content)
        self.assertNotIn("types/691/icon", content)
        self.assertIn("types/603/icon?size=32", content)

    def test_mined_volume_ranks_by_m3_and_needs_no_price(self):
        ItemType.objects.create(id=1230, name="Veldspar", volume=0.1)
        ItemType.objects.create(id=22, name="Arkonor", volume=16)
        # fewer units, more volume
        add_stat(self.user, "mining", 1000, item_id=1230, item_name="Veldspar")
        add_stat(self.other, "mining", 50, character_id=2, item_id=22, item_name="Arkonor")
        rows, _public = self.cards()["Mined volume"]
        self.assertEqual([row[5:8] for row in rows], [(800, "m³", False), (100, "m³", True)])

    def test_year_totals_rank_everyone_without_the_names_not_shared(self):
        third, _ = create_main("third", 3)
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.other, "isk_earned", 500, character_id=2)
        add_stat(third, "isk_earned", 300, character_id=3)
        Share.objects.create(user=self.user, year=2026)
        Share.objects.create(user=third, year=2026)
        self.assertEqual(
            self.cards()["ISK earned"][0],
            [
                (None, None, None, 0, "", 500, "ISK", False, None, 0),
                (third.pk, 3, "Character 3", 0, "", 300, "ISK", False, None, 0),
                (self.user.pk, 1, "Character 1", 0, "", 100, "ISK", True, None, 0),
            ],
        )

    def test_insurance_job_fees_and_trade_rank_one_ref_type_each(self):
        Share.objects.create(user=self.user, year=2026)
        for value, metric, ref_type in (
            (1, "isk_earned", "bounty_prizes"),
            (2, "isk_earned", "insurance"),
            # the premium is no payout
            (4, "isk_spent", "insurance"),
            (8, "isk_spent", "manufacturing"),
            (16, "isk_spent", "reaction"),
            (32, "isk_spent", "industry_job_tax"),
            (1024, "isk_spent", "copying"),
            (2048, "isk_spent", "researching_technology"),
            (64, "isk_earned", "market_transaction"),
            (128, "market_bought", ""),
        ):
            add_stat(self.user, metric, value, item_name=ref_type)
        add_stat(self.user, "ansiblex_jumps", 256)
        add_stat(self.user, "pvp_solo_kills", 512)
        # the gain is derived from another metric
        add_stat(self.user, "skill_points", 1000, month=4)
        add_stat(self.user, "skill_points", 1500)
        self.assertEqual(
            {label: rows[0][5:7] for label, (rows, _public) in self.cards().items()},
            {
                "ISK earned": (67, "ISK"),
                "Insurance payouts": (2, "ISK"),
                "Spent on manufacturing": (8, "ISK"),
                "Spent on reactions": (16, "ISK"),
                "Spent on research and copying": (3072, "ISK"),
                "Sold": (64, "ISK"),
                "Bought": (128, "ISK"),
                "Ansiblex jumps": (256, ""),
                "Solo kills": (512, ""),
                "Skill points gained": (500, "SP"),
            },
        )

    def test_records_are_single_values_of_everyone_without_the_names_not_shared(self):
        third, _ = create_main("third", 3)
        for user in (self.user, third):
            Share.objects.create(user=user, year=2026)
        # across the turn of the month; the other has not shared: ranked, but nothing says who it is
        for month, day in ((5, 31), (6, 1)):
            add_stat(self.user, "active_day", 1, month=month, item_id=day)
        add_stat(third, "active_day", 1, character_id=3, item_id=7)
        for day in (1, 2, 3):
            add_stat(self.other, "active_day", 1, character_id=2, item_id=day)
        # neither their sum nor the later one, but the bigger one
        for month, value in ((5, 60), (6, 50)):
            add_stat(self.user, "pvp_biggest_kill", value, month=month, item_id=587, item_name="Rifter")
        add_stat(third, "pvp_biggest_kill", 100, character_id=3, item_id=603, item_name="Merlin")
        add_stat(third, "npc_best_day", 1, character_id=3, item_id=7)
        # each with their own type, once
        for month, value in ((5, 6), (6, 7)):
            add_stat(self.user, "pvp_lost_ships", value, month=month, item_id=12005, item_name="Ishtar")
        add_stat(self.user, "pvp_lost_ships", 10, item_id=17926, item_name="Cruor")
        add_stat(self.other, "pvp_lost_ships", 15, character_id=2, item_id=3764, item_name="Leviathan")
        add_stat(third, "market_biggest_sale", 999, character_id=3, item_id=34, item_name="5 × Tritanium")
        add_stat(self.other, "market_biggest_buy", 70, character_id=2, item_id=587, item_name="Rifter")
        mine, thirds = (self.user.pk, 1, "Character 1"), (third.pk, 3, "Character 3")
        self.assertEqual(
            {label: rows for label, (rows, _public) in self.cards().items()},
            {
                "Longest streak": [
                    (None, None, None, 0, "", 3, "days", False, None, 0),
                    (*mine, 0, "", 2, "days", True, None, 0),
                    (*thirds, 0, "", 1, "day", False, None, 0),
                ],
                "Biggest kill": [
                    (*thirds, 603, "Merlin", 100, "ISK", False, None, 0),
                    (*mine, 587, "Rifter", 60, "ISK", True, None, 0),
                ],
                "Most ships lost of one type": [
                    (None, None, None, 3764, "Leviathan", 15, "", False, None, 0),
                    (*mine, 12005, "Ishtar", 13, "", True, None, 0),
                ],
                "Most NPCs in a day": [(*thirds, 0, date(2026, 5, 7), 1, "NPC", False, None, 0)],
                "Biggest sale": [(*thirds, 34, "5 × Tritanium", 999, "ISK", False, None, 0)],
                "Biggest purchase": [(None, None, None, 587, "Rifter", 70, "ISK", False, None, 0)],
            },
        )

    def on_kill(self, killmail_id, *character_ids, is_loss=False):
        for character_id in character_ids:
            ZkillKill.objects.create(
                killmail_id=killmail_id,
                killmail_hash="h",
                character_id=character_id,
                is_loss=is_loss,
                killed_at=datetime(2026, 5, 1, tzinfo=dt_timezone.utc),
                value=1,
            )

    def test_a_kill_of_several_players_stands_once_and_names_who_else_was_on_it(self):
        third, _ = create_main("third", 3)
        fourth, _ = create_main("fourth", 4)
        victim, _ = create_main("victim", 5)
        create_character(self.user, 6)
        for user in (self.user, third):
            Share.objects.create(user=user, year=2026)
        for user, character_id in ((self.user, 1), (self.other, 2), (fourth, 4)):
            add_stat(user, "pvp_biggest_kill", 60, character_id=character_id, item_name="Rifter", killmail_id=10)
        # on the same kill, but with a bigger one of their own
        add_stat(third, "pvp_biggest_kill", 90, character_id=3, item_name="Merlin", killmail_id=11)
        # an alt is no other player, a victim of ours was not on the killers' side, 99 is nobody's character
        self.on_kill(10, 1, 2, 3, 4, 6, 99)
        self.on_kill(10, 5, is_loss=True)
        self.on_kill(11, 3)

        # the shared player stands for the kill
        self.assertEqual(
            self.cards()["Biggest kill"][0],
            [
                (third.pk, 3, "Character 3", 0, "Merlin", 90, "ISK", False, None, 11),
                (self.user.pk, 1, "Character 1", 0, "Rifter", 60, "ISK", True, (3, "Character 3, 2 × Anonymous", False), 10),
            ],
        )
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertContains(response, 'title="Character 3, 2 × Anonymous">+3</span>')
        self.assertContains(response, "eos_wrapped/tooltips")
        for trace in ("Character 2", "Character 4", "Character 5"):
            self.assertNotContains(response, trace)

    def test_kills_built_before_the_killmail_was_stored_stay_apart(self):
        add_stat(self.user, "pvp_biggest_kill", 60, item_name="Rifter")
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_name="Rifter")
        self.assertEqual([row[-2] for row in self.cards()["Biggest kill"][0]], [None, None])

    def test_links_a_kill_to_zkillboard_once_anyone_on_it_shared_and_a_loss_once_its_victim_did(self):
        third, _ = create_main("third", 3)
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_id=587, item_name="Rifter", killmail_id=10)
        add_stat(self.other, "pvp_biggest_loss", 50, character_id=2, item_id=603, item_name="Merlin", killmail_id=12)
        self.on_kill(10, 2, 3)
        kill, loss = (f'href="https://zkillboard.com/kill/{killmail_id}/"' for killmail_id in (10, 12))
        url = reverse("eos_wrapped:ranking", args=[2026])

        self.assertNotContains(self.client.get(url), "zkillboard.com")

        # the row still says "Anonymous": the one who shared is behind the "+1"
        Share.objects.create(user=third, year=2026)
        response = self.client.get(url)
        self.assertContains(response, kill, count=1)
        self.assertNotContains(response, loss)

        Share.objects.create(user=self.other, year=2026)
        response = self.client.get(url)
        self.assertContains(response, kill, count=1)
        self.assertContains(response, loss, count=1)

    def test_page_hides_who_holds_a_record_until_shared(self):
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_id=587, item_name="Rifter")
        url = reverse("eos_wrapped:ranking", args=[2026])
        response = self.client.get(url)
        self.assertContains(response, "Anonymous")
        self.assertContains(response, "60 ISK")
        for trace in ("Character 2", "characters/2/", self.review_url(self.other)):
            self.assertNotContains(response, trace)
        Share.objects.create(user=self.other, year=2026)
        response = self.client.get(url)
        self.assertNotContains(response, "Anonymous")
        self.assertContains(response, "Character 2")

    def test_marks_the_viewers_own_row_for_the_viewer_only_and_keeps_it_anonymous(self):
        add_stat(self.user, "npc_best_day", 5, item_id=7)
        url = reverse("eos_wrapped:ranking", args=[2026])

        response = self.client.get(url)
        self.assertContains(response, 'class="table-active"', count=1)
        self.assertContains(response, ">You</span>", count=1)
        # not shared: the viewer sees the row as everyone else does
        self.assertContains(response, "Anonymous")
        self.assertNotContains(response, "characters/1/portrait?size=32")

        self.client.force_login(self.other)
        response = self.client.get(url)
        self.assertContains(response, "Anonymous")
        self.assertNotContains(response, "table-active")
        self.assertNotContains(response, ">You</span>")

    def test_marks_a_kill_listed_under_someone_else_when_the_viewer_was_on_it(self):
        Share.objects.create(user=self.other, year=2026)
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_name="Rifter", killmail_id=10)
        self.on_kill(10, 1, 2)

        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))

        self.assertContains(response, 'class="table-active"', count=1)
        self.assertContains(response, ">You</span>", count=1)
        # behind the "+1", not behind the name of the other
        content = response.content.decode()
        self.assertLess(content.index(">+1</span>"), content.index(">You</span>"))

    def test_player_without_a_main_is_listed_by_username(self):
        Share.objects.create(user=self.other, year=2026)
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_id=587, item_name="Rifter")
        self.other.profile.main_character = None
        self.other.profile.save()
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertContains(response, f">{self.other.username}</a>")
        self.assertContains(response, "Rifter")
        # the navbar shows the logged-in user's portrait, so look at the table only
        self.assertNotIn("/portrait", response.content.decode().split("<tbody>")[1].split("</tbody>")[0])

    def test_a_public_category_names_everyone_without_opening_their_review(self):
        third, _ = create_main("third", 3)
        for key in ("pvp_biggest_kill", "insurance"):
            PublicRanking.objects.create(key=key)
        add_stat(self.other, "pvp_biggest_kill", 60, character_id=2, item_name="Rifter", killmail_id=10)
        self.on_kill(10, 2, 3)
        add_stat(self.other, "isk_earned", 5, character_id=2, item_name="insurance")
        # not public, one category of each kind
        add_stat(self.other, "pvp_biggest_loss", 50, character_id=2, item_name="Merlin", killmail_id=12)

        named, anonymous = (None, 2, "Character 2"), (None, None, None)
        self.assertEqual(
            self.cards(),
            {
                "Biggest kill": ([(*named, 0, "Rifter", 60, "ISK", False, (1, "Character 3", False), 10)], True),
                "Biggest loss": ([(*anonymous, 0, "Merlin", 50, "ISK", False, None, 0)], False),
                # the same value has no name under "ISK earned", which is not public
                "ISK earned": ([(*anonymous, 0, "", 5, "ISK", False, None, 0)], False),
                "Insurance payouts": ([(*named, 0, "", 5, "ISK", False, None, 0)], True),
            },
        )
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertContains(response, "characters/2/portrait?size=32")
        self.assertContains(response, ">Public</span>", count=2)
        self.assertNotContains(response, self.review_url(self.other))
        self.assertEqual(self.client.get(self.review_url(self.other)).status_code, 404)

        # whoever shares gets the link back
        Share.objects.create(user=self.other, year=2026)
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertContains(response, self.review_url(self.other))

    def rows(self, label):
        """[(place, value, own row)] of one card."""
        cards = [card for _title, _colour, cards in reviews.ranking(2026, self.user.pk) for card in cards]
        rows = next(rows for card, _icon, rows, _public, _single in cards if str(card) == label)
        return [(row[0], row[6], row[8]) for row in rows]

    def add_ahead(self, metric, count, **kwargs):
        """`count` more players, with the values 101, 102, ..."""
        for number in range(1, count + 1):
            user, _ = create_main(f"ahead {number}", 100 + number)
            add_stat(user, metric, 100 + number, character_id=100 + number, **kwargs)

    def test_a_viewer_below_the_best_gets_their_own_row_with_its_place(self):
        self.add_ahead("pvp_kills", 12)
        add_stat(self.user, "pvp_kills", 7)
        add_stat(self.other, "pvp_kills", 5, character_id=2)
        best = [(place, 113 - place, False) for place in range(1, 11)]
        self.assertEqual(self.rows("PvP kills"), [*best, (13, 7, True)])

        url = reverse("eos_wrapped:ranking", args=[2026])
        response = self.client.get(url)
        self.assertContains(response, "<td>13.</td>")
        self.assertContains(response, "table-group-divider", count=1)
        # for the viewer only, and nothing without a value
        self.client.force_login(create_viewer("nobody", 3))
        response = self.client.get(url)
        self.assertNotContains(response, "<td>13.</td>")
        self.assertNotContains(response, "table-group-divider")

    def test_a_viewer_among_the_best_stands_once(self):
        self.add_ahead("pvp_kills", 12)
        add_stat(self.user, "pvp_kills", 104)
        rows = self.rows("PvP kills")
        self.assertEqual(len(rows), 10)
        self.assertEqual([row for row in rows if row[2]], [(10, 104, True)])

    def test_a_kill_below_the_best_is_the_viewers_under_someone_elses_name_too(self):
        self.add_ahead("pvp_biggest_kill", 10)
        Share.objects.create(user=self.other, year=2026)
        for user, character_id in ((self.user, 1), (self.other, 2)):
            add_stat(user, "pvp_biggest_kill", 60, character_id=character_id, killmail_id=10)
        self.on_kill(10, 1, 2)
        # under the other's name, so not the viewer's own row but one they are on
        self.assertEqual(self.rows("Biggest kill")[10:], [(11, 60, False)])
        self.assertEqual(self.cards()["Biggest kill"][0][-1][-2], (1, "1 × Anonymous", True))

    def test_a_kill_among_the_best_under_someone_elses_name_brings_no_second_row(self):
        self.add_ahead("pvp_biggest_kill", 12)
        add_stat(self.other, "pvp_biggest_kill", 500, character_id=2, killmail_id=10)
        # the snapshot was built before the viewer's side of the kill arrived
        add_stat(self.user, "pvp_biggest_kill", 60, killmail_id=11)
        self.on_kill(10, 1, 2)
        self.assertEqual(len(self.rows("Biggest kill")), 10)

    def test_leads_to_the_own_review_of_whoever_has_data(self):
        add_stat(self.other, "pvp_kills", 5, character_id=2)
        url = reverse("eos_wrapped:ranking", args=[2026])
        self.assertNotContains(self.client.get(url), "Curious about your own numbers?")

        add_stat(self.user, "pvp_kills", 5)
        response = self.client.get(url)
        self.assertContains(response, "Curious about your own numbers?")
        own = reverse("eos_wrapped:review", args=[2026, self.user.pk])
        self.assertContains(response, f'<a class="alert-link" href="{own}">To your year 2026</a>', html=True)

    def test_the_story_ends_with_a_link_to_the_ranking(self):
        add_stat(self.user, "pvp_kills", 5)
        response = self.client.get(reverse("eos_wrapped:review", args=[2026, self.user.pk]))
        url = reverse("eos_wrapped:ranking", args=[2026])
        self.assertContains(
            response, f'<a class="btn btn-outline-light btn-lg" href="{url}">To the ranking</a>', count=1, html=True
        )

    def test_an_update_does_not_show_the_values_of_the_old_version(self):
        self.assertIn(__version__, reviews.RANKING_KEY.format(2026))
        self.assertNotEqual(reviews.RANKING_KEY.format(2026), reviews.RANKING_KEY.format(2027))

    def test_values_come_from_the_cache_but_names_do_not(self):
        add_stat(self.other, "pvp_kills", 5, character_id=2)
        self.assertEqual(self.cards()["PvP kills"][0][0][:3], (None, None, None))
        add_stat(self.other, "pvp_kills", 5, character_id=2, month=6)
        Share.objects.create(user=self.other, year=2026)
        with mock.patch("eos_wrapped.review.ranked_values") as ranked_values:
            row = self.cards()["PvP kills"][0][0]
        ranked_values.assert_not_called()
        self.assertEqual((row[2], row[5]), ("Character 2", 5))
        Share.objects.all().delete()
        self.assertIsNone(self.cards()["PvP kills"][0][0][2])

        reviews.cache_ranking(2026)
        self.assertEqual(self.cards()["PvP kills"][0][0][5], 10)

    def test_only_players_in_the_alliance_now_are_ranked(self):
        # one alt inside is enough
        EveCharacter.objects.filter(character_id=1).update(alliance_id=OTHER_ALLIANCE_ID)
        create_character(self.user, 11)
        add_stat(self.user, "pvp_kills", 7)
        add_stat(self.other, "pvp_kills", 9, character_id=2)
        for user, character_id in ((self.user, 1), (self.other, 2)):
            add_stat(user, "pvp_biggest_kill", 60, character_id=character_id, killmail_id=10)
        self.on_kill(10, 1, 2)
        self.assertEqual(self.rows("PvP kills"), [(1, 9, False), (2, 7, True)])

        # without a new build: the values are cached
        EveCharacter.objects.filter(character_id=2).update(alliance_id=OTHER_ALLIANCE_ID)
        self.assertEqual(self.rows("PvP kills"), [(1, 7, True)])
        # nor does the kill count them among the others
        self.assertIsNone(self.cards()["Biggest kill"][0][0][-2])
        self.assertEqual(reviews.own_places(self.user.pk, 2026)["pvp_kills"], (1, 1, 7))

    def test_ansiblex_jumps_show_the_fees_paid_in_brackets(self):
        add_stat(self.user, "ansiblex_jumps", 1200)
        add_stat(self.user, "isk_spent", 3_000_000, item_name="structure_gate_jump")
        add_stat(self.user, "isk_spent", 5, item_name="brokers_fee")
        add_stat(self.other, "ansiblex_jumps", 3, character_id=2)
        content = self.client.get(reverse("eos_wrapped:ranking", args=[2026])).content.decode()
        self.assertIn("1.200 (3.000.000 ISK)</td>", content)
        self.assertEqual([row[4:7] for row in self.cards()["Ansiblex jumps"][0]], [("", 1200, "(3.000.000 ISK)"), ("", 3, "")])

    def test_page_renders(self):
        Share.objects.create(user=self.user, year=2026)
        add_stat(self.user, "pvp_kills", 7)
        response = self.client.get(reverse("eos_wrapped:ranking", args=[2026]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Character 1")
        # every card's header in the colour of its theme, themes in their order
        self.assertEqual(
            re.findall(r'card-header text-bg-(\w+)', response.content.decode()),
            [colour for _title, colour, keys in reviews.THEMES for _key in keys],
        )
        # the navbar shows the logged-in user's portrait too, but at size 64
        self.assertContains(response, "characters/1/portrait?size=32")


class FavouriteShipTest(ReviewTestCase):
    def test_most_flown_ship_and_weapon_have_a_picture_in_the_story_only(self):
        # without a figure the PvP card counts as empty and is hidden
        add_stat(self.user, "pvp_kills", 4)
        add_stat(self.user, "pvp_ships", 1, item_id=603, item_name="Merlin")
        add_stat(self.user, "pvp_ships", 3, item_id=587, item_name="Rifter")
        add_stat(self.user, "pvp_weapons", 1, item_id=2881, item_name="150mm")
        add_stat(self.user, "pvp_weapons", 3, item_id=2873, item_name="125mm")
        content = self.client.get(self.review_url(self.user)).content.decode()
        overview, story = content.split('id="eos-wrapped-story"')
        self.assertNotIn("/render", overview)
        self.assertIn("types/587/icon?size=32", overview)
        self.assertIn("types/587/render?size=256", story)
        self.assertNotIn("types/603/", story)
        self.assertIn("types/2873/icon?size=64", story)
        self.assertNotIn("types/2881/", story)


class AnsiblexRoutesTest(ReviewTestCase):
    def routes(self):
        page = reviews.page(self.user, 2026, own=True)
        return next(entry["tops"][0][2] for entry in page["cards"] if entry["card"].key == "ansiblex")

    def test_jumps_on_no_listed_route_stand_below_the_list(self):
        add_stat(self.user, "ansiblex_jumps", 100)
        for jumps in range(1, 7):
            add_stat(self.user, "ansiblex_routes", jumps, item_name=f"A ↔ {jumps}")
        self.assertEqual(
            [(str(name), jumps) for _, name, jumps in self.routes()],
            [("A ↔ 6", 6), ("A ↔ 5", 5), ("A ↔ 4", 4), ("A ↔ 3", 3), ("A ↔ 2", 2), ("Other Ansiblexes", 80)],
        )
        self.assertContains(self.client.get(self.review_url(self.user)), "Other Ansiblexes", count=1)

    def test_no_rest_without_one_and_no_list_without_a_known_route(self):
        add_stat(self.user, "ansiblex_jumps", 3)
        self.assertEqual(self.routes(), [])
        add_stat(self.user, "ansiblex_routes", 3, item_name="A ↔ B")
        self.assertEqual(self.routes(), [(0, "A ↔ B", 3)])


class IconTest(ReviewTestCase):
    def test_rows_with_a_type_show_its_icon_and_the_others_none(self):
        add_stat(self.user, "isk_earned", 100, item_name="bounty_prizes")
        add_stat(self.user, "npc_kills", 5, item_id=2382, item_name="Guristas Arrogator")
        add_stat(self.user, "pvp_biggest_loss", 60, item_id=587, item_name="Rifter")
        # item_id is the day of the month here: no type
        add_stat(self.user, "npc_best_day", 5, item_id=18)
        for url in (self.review_url(self.user), reverse("eos_wrapped:ranking", args=[2026])):
            response = self.client.get(url)
            self.assertContains(response, "types/587/icon?size=32", count=1)
            self.assertNotContains(response, "types/18/icon")
            # what the filter makes of type 0: a broken image
            for broken in ("types/0/icon", 'src=""'):
                self.assertNotContains(response, broken)
        self.assertContains(self.client.get(self.review_url(self.user)), "types/2382/icon?size=32", count=1)

    def test_every_card_title_has_a_symbol(self):
        # the second one brings the highlights card
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.user, "active_day", 1, item_id=3)
        for url in (self.review_url(self.user), reverse("eos_wrapped:ranking", args=[2026])):
            content = self.client.get(url).content.decode()
            titles = content.count('<div class="card-header')
            self.assertGreater(titles, 10)
            self.assertEqual(len(re.findall(r'<div class="card-header[^"]*"><i class="fa-solid fa-[a-z]', content)), titles)


class StoryTest(ReviewTestCase):
    def test_one_slide_per_card_with_data_between_intro_and_end(self):
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.user, "pvp_kills", 4)
        add_stat(self.user, "pvp_ships", 3, item_id=587, item_name="Rifter")
        # the page holds the empty cards too: they get no slide
        response = self.client.get(self.review_url(self.user))
        self.assertContains(response, 'data-bs-target="#eos-wrapped-story"')
        self.assertContains(response, 'class="carousel-item', count=4)
        self.assertContains(response, "types/587/render?size=256", count=1)

    def test_the_biggest_kill_shows_its_ship_the_biggest_loss_does_not(self):
        # records alone count as a year without data
        add_stat(self.user, "isk_earned", 100)
        add_stat(self.user, "pvp_biggest_kill", 900, item_id=24690, item_name="Vulture")
        add_stat(self.user, "pvp_biggest_loss", 60, item_id=587, item_name="Rifter")
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertEqual(re.findall(r"types/(\d+)/render", content), ["24690"])

    def test_the_pvp_slide_shows_the_biggest_kill_too(self):
        add_stat(self.user, "pvp_kills", 4)
        add_stat(self.user, "pvp_biggest_kill", 900, item_id=24690, item_name="Vulture")
        add_stat(self.user, "pvp_biggest_loss", 60, item_id=587, item_name="Rifter")
        content = self.client.get(self.review_url(self.user)).content.decode()
        slide = content.split('<p class="eos-wrapped-story-kicker">PvP</p>')[1].split('class="carousel-item')[0]
        self.assertIn("Biggest kill: 900 ISK", slide)
        self.assertIn("Vulture", slide)
        self.assertEqual(re.findall(r"types/(\d+)/render", slide), ["24690"])
        self.assertNotIn("Biggest loss", slide)

    def test_the_biggest_kill_without_a_known_ship_shows_no_picture(self):
        add_stat(self.user, "pvp_kills", 4)
        add_stat(self.user, "pvp_biggest_kill", 900)
        response = self.client.get(self.review_url(self.user))
        # highlights card, highlights slide, PvP slide, end slide
        self.assertContains(response, "Biggest kill", count=4)
        self.assertContains(response, "900 ISK", count=4)
        self.assertNotContains(response, "eos-wrapped-story-ship")

    def test_activity_slide_shows_the_favourite_time(self):
        add_stat(self.user, "active_hours", 3)
        add_stat(self.user, "active_slot", 3, item_id=2 * 24 + 20)
        response = self.client.get(self.review_url(self.user))
        self.assertContains(response, "20:00-21:00", count=2)

    def test_shared_page_has_it_too(self):
        add_stat(self.other, "isk_earned", 100, character_id=2)
        Share.objects.create(user=self.other, year=2026)
        response = self.client.get(self.review_url(self.other))
        self.assertContains(response, 'id="eos-wrapped-story"')

    def test_scripts_carry_their_hash(self):
        # sri_static writes the attributes in no fixed order
        add_stat(self.user, "isk_earned", 100)
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertRegex(content, r'<script(?=[^>]*integrity="sha)[^>]*eos_wrapped/story\.[0-9a-f]+\.js"')
        self.assertRegex(content, r'<link(?=[^>]*integrity="sha)[^>]*eos_wrapped/story\.[0-9a-f]+\.css"')

    def test_nothing_without_data(self):
        response = self.client.get(self.review_url(self.user))
        self.assertNotContains(response, "eos-wrapped-story")
        self.assertNotContains(response, "eos_wrapped/story")


class StoryExtrasTest(ReviewTestCase):
    def page(self):
        return reviews.page(self.user, 2026, own=True)

    def add_ships(self, *names, group, meta=2):
        """Ships of one class; their ids start at the group's."""
        group, _ = ItemGroup.objects.get_or_create(id=group, name=f"Group {group}")
        for number, name in enumerate(names):
            ItemType.objects.create(id=group.pk + number, name=name, group=group, meta_group_id_raw=meta, published=True)

    def test_quiz_offers_the_favourite_and_two_ships_like_it(self):
        self.add_ships("Ishtar", "Cerberus", "Muninn", "Zealot", group=1000)
        self.add_ships("Gila", group=1500, meta=4)
        ItemType.objects.create(id=1900, name="Unpublished", group_id=1000, meta_group_id_raw=2)
        ItemType.objects.create(id=1901, name="Faction", group_id=1000, meta_group_id_raw=4, published=True)
        add_stat(self.user, "pvp_kills", 9)
        add_stat(self.user, "pvp_ships", 5, item_id=1000, item_name="Ishtar")
        # as often as the favourite: would be right too
        add_stat(self.user, "pvp_ships", 5, item_id=1003, item_name="Zealot")

        quiz = self.page()["quiz"]
        self.assertEqual((quiz["ship_id"], quiz["kills"]), (1000, 5))
        self.assertEqual(sorted(name for _id, name in quiz["choices"]), ["Cerberus", "Ishtar", "Muninn"])

        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertEqual(len(re.findall(r'class="eos-wrapped-story-choice"', content)), 3)
        self.assertEqual(len(re.findall(r'class="eos-wrapped-story-choice" data-right>', content)), 1)
        self.assertIn("Ishtar, on 5 kills", content)
        # before the slide that gives it away
        self.assertLess(content.index("eos-wrapped-story-quiz"), content.index('eos-wrapped-story-kicker">PvP</p>'))

    def test_no_quiz_without_two_ships_like_it(self):
        self.add_ships("Nyx", "Aeon", group=1000)
        add_stat(self.user, "pvp_kills", 9)
        add_stat(self.user, "pvp_ships", 5, item_id=1000, item_name="Nyx")
        self.assertIsNone(self.page()["quiz"])
        self.assertNotContains(self.client.get(self.review_url(self.user)), "eos-wrapped-story-quiz")

    def test_months_are_measured_against_the_best_one(self):
        for month, value in ((2, 50), (5, 150), (5, 50)):
            add_stat(self.user, "isk_earned", value, month=month, item_name=f"source {value}")
        add_stat(self.user, "isk_earned", 999, year=2025)
        months = next(entry["months"] for entry in self.page()["cards"] if entry["card"].key == "isk_earned")
        self.assertEqual(len(months), 12)
        self.assertEqual([row[1:] for row in months if row[1]], [(50, 25), (200, 100)])
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertEqual(content.count('class="eos-wrapped-story-best"'), 1)

    def test_place_and_title_of_the_best_category(self):
        for user, character_id, kills, missions in ((self.user, 1, 5, 9), (self.other, 2, 8, 3)):
            add_stat(user, "pvp_kills", kills, character_id=character_id)
            add_stat(user, "missions", missions, character_id=character_id)
        page = self.page()
        places = {entry["card"].key: entry["place"] for entry in page["cards"] if entry["place"]}
        self.assertEqual(places, {"pvp": (2, 2, 5), "missions": (1, 2, 9)})
        self.assertEqual(str(page["pilot_title"]), "Epic Hero")
        self.assertEqual([(str(row[0]), *row[2:]) for row in page["best_places"]], [("Missions", 9, "", 1, 2), ("PvP kills", 5, "", 2, 2)])
        response = self.client.get(self.review_url(self.user))
        # its slide and the end slide
        self.assertContains(response, "Place 1 of 2", count=2)
        self.assertContains(response, "Epic Hero", count=1)

    def test_place_is_the_one_of_the_ranking_page(self):
        # one kill of both stands there once, and the third is second, not third
        third, _ = create_main("third", 3)
        for user, character_id in ((self.user, 1), (self.other, 2)):
            add_stat(user, "pvp_biggest_kill", 60, character_id=character_id, killmail_id=10)
        add_stat(third, "pvp_biggest_kill", 50, character_id=3, killmail_id=11)
        self.assertEqual(reviews.own_places(third.pk, 2026), {"pvp_biggest_kill": (2, 2, 50)})

    def test_every_ranking_category_has_a_title(self):
        self.assertEqual(sorted(reviews.TITLES), sorted(reviews.LABELS))

    def test_cards_and_slides_share_the_colour_of_their_theme(self):
        add_stat(self.user, "pvp_kills", 5)
        add_stat(self.user, "mining", 500, item_id=1230, item_name="Veldspar")
        ItemType.objects.create(id=1230, name="Veldspar", volume=0.1)
        content = self.client.get(self.review_url(self.user)).content.decode()
        # a hidden, empty card has more classes than "col"
        shown = r'<div class="col">\s*<div class="card h-100">\s*<div class="card-header text-bg-(\w+)'
        self.assertEqual(re.findall(shown, content), ["danger", "info"])
        self.assertEqual(re.findall(r"eos-wrapped-story-slide eos-wrapped-story-(\w+)", content)[-2:], ["danger", "info"])

    def test_cards_stand_in_the_order_of_the_ranking(self):
        # dict: each colour once, where it comes first
        themes = [colour for _title, colour, _keys in reviews.THEMES]
        colours = [card.colour for card in reviews.CARDS]
        self.assertEqual(list(dict.fromkeys(colours)), themes)
        self.assertEqual(colours, sorted(colours, key=themes.index))

    def test_an_icon_marks_the_value_of_a_single_character_and_in_the_ranking_the_others_too(self):
        add_stat(self.user, "npc_best_day", 5, item_id=7)
        add_stat(self.user, "pvp_biggest_loss", 60, item_name="Rifter")
        add_stat(self.user, "isk_earned", 100)
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertEqual(re.findall(r'<dt class="col-5 mb-2">([^<]+?)\s*<span role="img"', content), ["Biggest loss"])
        # card and slide, and the skill points on their (empty) card
        self.assertEqual(content.count('title="Single character"'), 3)
        self.assertNotIn("All characters together", content)
        self.assertIn("tooltips", content)
        content = self.client.get(reverse("eos_wrapped:ranking", args=[2026])).content.decode()
        self.assertEqual(content.count('title="Single character"'), 7)
        self.assertEqual(content.count('title="All characters together"'), len(reviews.LABELS) - 7)

    def test_figures_of_the_ranking_stand_on_their_cards(self):
        for value, metric, ref_type in (
            (2, "isk_earned", "insurance"),
            (8, "isk_spent", "manufacturing"),
            (16, "isk_spent", "reaction"),
            (32, "isk_spent", "copying"),
        ):
            add_stat(self.user, metric, value, item_name=ref_type)
        for runs, type_id, name in ((7, 603, "Merlin"), (5, 587, "Rifter")):
            add_stat(self.user, "manufacturing_products", runs, item_id=type_id, item_name=name)
        page = self.page()
        self.assertEqual(figures(page, "pvp")[-1], 2)
        self.assertEqual(figures(page, "manufacturing"), [7, 0, 0, 8])
        self.assertEqual(figures(page, "reaction"), [0, 0, 0, 16])
        self.assertEqual(figures(page, "science"), [0, 0, 0, 32])
        # the large figure of the slide is the one the ranking counts
        places = {entry["card"].key: entry["place"] for entry in page["cards"]}
        self.assertEqual(places["manufacturing"][:2], (1, 1))


class HeaderTest(ReviewTestCase):
    def test_shows_portrait_and_logos_of_the_main(self):
        response = self.client.get(self.review_url(self.user))
        # the navbar shows the logged-in main at size 64; the header's sizes are its own
        self.assertContains(response, "images.evetech.net/characters/1/portrait?size=128")
        self.assertContains(response, "images.evetech.net/corporations/98000001/logo?size=32")
        self.assertContains(response, "images.evetech.net/alliances/")

    def test_no_alliance_logo_without_an_alliance(self):
        loner, _ = create_main("loner", 4, alliance_id=None)
        loner.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
        self.client.force_login(loner)
        response = self.client.get(self.review_url(loner))
        self.assertContains(response, "images.evetech.net/characters/4/portrait?size=128")
        # the filter gives an empty URL for no alliance: a broken image, not a missing one
        self.assertNotContains(response, 'src=""')


class BannerTest(ReviewTestCase):
    def test_review_and_ranking_show_the_years_banner_instead_of_the_page_header(self):
        for url in (self.review_url(self.user), reverse("eos_wrapped:ranking", args=[2026])):
            response = self.client.get(url)
            # the manifest storage puts a hash between name and extension
            self.assertContains(response, "eos_wrapped/banner-2026.")
            # the review has an extra_css block of its own and would drop the base's
            self.assertContains(response, "eos_wrapped/banner.")
            self.assertContains(response, 'class="eos-wrapped-banner ')
            self.assertNotContains(response, "aa-page-header")

    def test_the_story_opens_with_its_own_picture_not_the_flat_banner(self):
        # without data there is no story
        add_stat(self.user, "isk_earned", 100)
        content = self.client.get(self.review_url(self.user)).content.decode()
        self.assertRegex(content, r'<img src="[^"]*eos_wrapped/intro-2026\.[^"]*" class="eos-wrapped-story-backdrop"')
        self.assertRegex(content, r'<source media="\(orientation: portrait\)" srcset="[^"]*eos_wrapped/intro-portrait-2026\.')
        self.assertEqual(content.count("eos_wrapped/banner-2026."), 1)

    # mocked rather than a year picked without a file: every banner added later would break the test
    @mock.patch("eos_wrapped.views.finders.find", return_value=None)
    def test_a_year_without_its_own_file_shows_the_page_header(self, _find):
        ActiveYear.objects.create(year=2025)
        for url in (
            reverse("eos_wrapped:review", args=[2025, self.user.pk]),
            reverse("eos_wrapped:ranking", args=[2025]),
        ):
            response = self.client.get(url)
            self.assertNotContains(response, "banner-")
            self.assertContains(response, "aa-page-header")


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

    @mock.patch("eos_wrapped.views.finders.find", return_value="/any/banner.webp")
    def test_shows_no_banner(self, _find):
        self.assertNotContains(self.page(), "banner-")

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
        self.assertContains(response, 'aria-valuenow="66"')
        self.assertContains(response, 'style="width: 66%"')
        self.assertContains(response, "eos_wrapped/status.")

    def test_a_paused_chain_shows_until_when_and_how_far_it_got(self):
        self.start_run(position=3, paused_until=datetime(2026, 12, 14, 13, 45, tzinfo=dt_timezone.utc))
        cache.add(LOCK_KEY, "lock")

        response = self.page()

        self.assertContains(response, "until 13:45")
        self.assertContains(response, 'aria-valuenow="66"')

    def test_no_progress_and_no_polling_without_a_running_chain(self):
        self.start_run(position=3, finished_at=timezone.now(), result=ZkillRun.DONE)

        response = self.page()

        self.assertNotContains(response, "progressbar")
        self.assertNotContains(response, "eos_wrapped/status.")

    def test_a_run_without_any_character_does_not_break_the_page(self):
        self.start_run()
        cache.add(LOCK_KEY, "lock")

        with mock.patch("eos_wrapped.views.included_users", return_value=[]), mock.patch(
            "eos_wrapped.tasks.included_users", return_value=[]
        ):
            self.assertContains(self.page(), 'aria-valuenow="0"')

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
        self.assertContains(response, '<td class="text-end">1.234</td>', html=True)
        self.assertContains(response, "Not built")

    def test_shows_the_data_basis_of_the_running_year(self):
        # the December before belongs to the year before
        SnapshotMonth.objects.create(year=2025, month=12, rows=1, sources={"killmails": 1000})
        SnapshotMonth.objects.create(year=2026, month=4, rows=1, sources={"killmails": 1200, "assets": 5})
        SnapshotMonth.objects.create(year=2026, month=5, rows=1, sources={"killmails": 300})

        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2026, 6, 2, tzinfo=dt_timezone.utc)):
            response = self.page()

        basis = dict(response.context["data_basis"])
        self.assertEqual((basis["Killmails"], basis["Assets"], basis["Implants"]), (1500, 5, None))
        self.assertContains(response, "Data basis 2026")
        self.assertContains(response, "<tr><td>Killmails</td><td class='text-end'>1.500</td></tr>", html=True)
        self.assertContains(response, "<tr><td>Implants</td><td class='text-end'>-</td></tr>", html=True)

    def test_says_whether_the_closed_months_need_a_rebuild(self):
        for year, month in ((2025, 12), (2026, 1), (2026, 2), (2026, 3)):
            SnapshotMonth.objects.create(year=year, month=month, rows=1, format=SNAPSHOT_FORMAT)
        # the nightly build renews these two: no reason to rebuild the year
        SnapshotMonth.objects.filter(year=2026, month__gte=2).update(format=0, late_kills=5)
        closed = SnapshotMonth.objects.filter(year=2026, month=1)

        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2026, 3, 5, tzinfo=dt_timezone.utc)):
            response = self.page()
            self.assertContains(response, "No rebuild needed.")
            self.assertContains(response, "Older version", count=2)

            closed.update(late_kills=1234)
            response = self.page()
            self.assertContains(response, "kills have arrived in closed months")
            self.assertContains(response, "+1.234")

            closed.update(format=SNAPSHOT_FORMAT - 1)
            self.assertContains(self.page(), "Rebuild needed: 1 month is")

            closed.delete()
            self.assertContains(self.page(), "Rebuild needed: 1 month is")

    def test_says_whether_kills_from_an_older_version_need_a_run(self):
        self.start_run(finished_at=timezone.now(), result=ZkillRun.DONE)
        # 99 is nobody's character: no run would fetch it
        for killmail_id, character_id in ((1, 3), (2, 3), (3, 5), (4, 99)):
            ZkillKill.objects.create(
                killmail_id=killmail_id, killmail_hash="h", character_id=character_id, is_loss=False, value=1,
                killed_at=datetime(2026, 5, 1, tzinfo=dt_timezone.utc), solo=False,
            )
        self.assertContains(self.page(), "the kills of 2 characters were stored by an older version")

        # fetched again: what is still empty, zKillboard no longer lists
        ZkillKill.objects.filter(killmail_id=1).update(victim_corporation_id=70)
        self.assertContains(self.page(), "the kills of 1 character were stored by an older version")
        ZkillKill.objects.filter(killmail_id=3).update(victim_corporation_id=0)
        response = self.page()
        self.assertNotContains(response, "Run needed")
        self.assertContains(response, "No stored kills from an older version.")

    def test_says_when_there_are_no_contacts_to_tell_blues_by(self):
        self.assertContains(self.page(), "aa-contacts has no contacts of the alliance")
        AllianceContact.objects.bulk_create(
            [AllianceContact(alliance=WrappedConfiguration.get_solo().alliance, contact_type="alliance", contact_id=500, standing=5)]
        )
        self.assertNotContains(self.page(), "aa-contacts has no contacts of the alliance")

    def test_fetch_missing_is_offered_only_after_a_run_that_left_characters_out(self):
        url = reverse("eos_wrapped:start_job", args=["missing"])
        self.assertNotContains(self.page(), url)

        self.start_run(finished_at=timezone.now(), result=ZkillRun.DONE)
        self.assertContains(self.page(), url)

        for character_id in (1, 3, 5):
            ZkillCharacter.objects.create(character_id=character_id, fetched_at=timezone.now())
        self.assertNotContains(self.page(), url)

    def test_fetching_the_missing_blocks_both_buttons_after_the_run_has_finished(self):
        self.start_run(finished_at=timezone.now(), result=ZkillRun.DONE)
        cache.add(LOCK_KEY, "lock")

        response = self.page()

        self.assertContains(response, " disabled>", count=2)
        self.assertContains(response, "Finished")

    def test_buttons_start_their_job(self):
        self.start_run(finished_at=timezone.now(), result=ZkillRun.DONE)
        for job, task in (("zkill", "fetch_zkill"), ("missing", "fetch_missing"), ("snapshot", "build_year")):
            url = reverse("eos_wrapped:start_job", args=[job])
            with self.subTest(job), mock.patch(f"eos_wrapped.views.{task}.delay") as delay:
                self.assertContains(self.page(), f'action="{url}"')
                self.assertContains(self.client.post(url, follow=True), "The job is queued.")
                delay.assert_called_once_with()

    def test_a_running_job_is_not_started_again(self):
        self.start_run()
        for job, task, lock in (
            ("zkill", "fetch_zkill", LOCK_KEY),
            ("missing", "fetch_missing", LOCK_KEY),
            ("snapshot", "build_year", SNAPSHOT_LOCK_KEY),
        ):
            cache.add(lock, "lock")
            with self.subTest(job), mock.patch(f"eos_wrapped.views.{task}.delay") as delay:
                response = self.client.post(reverse("eos_wrapped:start_job", args=[job]), follow=True)
                self.assertContains(response, "This job is already running.")
                delay.assert_not_called()
        self.assertContains(self.page(), " disabled>", count=3)

    @mock.patch("eos_wrapped.views.fetch_zkill.delay", side_effect=OperationalError)
    def test_a_dead_queue_is_reported(self, _delay):
        response = self.client.post(reverse("eos_wrapped:start_job", args=["zkill"]), follow=True)

        self.assertContains(response, "could not be started")

    @mock.patch("eos_wrapped.views.build_year.delay")
    def test_starting_needs_post_and_the_permission(self, delay):
        url = reverse("eos_wrapped:start_job", args=["snapshot"])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(reverse("eos_wrapped:start_job", args=["other"])).status_code, 404)

        reader, _ = create_main("reader", 7)
        reader.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
        self.client.force_login(reader)
        self.assertEqual(self.client.post(url).status_code, 302)
        delay.assert_not_called()


# as for StatusTest: django-solo and the ranking use the cache
@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class SettingsTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        for codename in ("basic_access", "view_status"):
            self.user.user_permissions.add(
                Permission.objects.get(codename=codename, content_type__app_label="eos_wrapped")
            )
        self.client.force_login(self.user)

    def page(self):
        response = self.client.get(reverse("eos_wrapped:settings"))
        self.assertEqual(response.status_code, 200)
        return response

    def test_page_and_its_link_need_the_permission(self):
        url = reverse("eos_wrapped:settings")
        review = reverse("eos_wrapped:review", args=[2026, self.user.pk])
        self.assertContains(self.client.get(review), f'href="{url}"')

        reader = create_viewer("reader", 7)
        self.client.force_login(reader)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertNotContains(self.client.get(reverse("eos_wrapped:review", args=[2026, reader.pk])), url)

    def test_every_page_shows_the_version_at_the_bottom(self):
        for name, args in (
            ("review", [2026, self.user.pk]),
            ("ranking", [2026]),
            ("status", []),
            ("settings", []),
        ):
            with self.subTest(name):
                response = self.client.get(reverse(f"eos_wrapped:{name}", args=args))
                self.assertContains(response, f"eos-wrapped {__version__}</footer>", count=1)

    def test_the_chosen_alliance_is_saved_and_preselected(self):
        other = EveAllianceInfo.objects.create(
            alliance_id=OTHER_ALLIANCE_ID, alliance_name="Other", alliance_ticker="OTHER"
        )
        url = reverse("eos_wrapped:set_alliance")
        self.assertRedirects(self.client.post(url, {"alliance": other.pk}), reverse("eos_wrapped:settings"))
        self.assertEqual(WrappedConfiguration.get_solo().alliance, other)
        self.assertContains(self.page(), f'<option value="{other.pk}" selected>Other</option>', html=True)

        for wrong in ("", "x", "0"):
            self.assertEqual(self.client.post(url, {"alliance": wrong}).status_code, 404)
        self.assertEqual(WrappedConfiguration.get_solo().alliance, other)

    def test_choosing_the_alliance_needs_post_and_the_permission(self):
        url = reverse("eos_wrapped:set_alliance")
        self.assertEqual(self.client.get(url).status_code, 405)
        other = EveAllianceInfo.objects.create(
            alliance_id=OTHER_ALLIANCE_ID, alliance_name="Other", alliance_ticker="OTHER"
        )
        self.client.force_login(create_viewer("reader", 7))
        self.assertEqual(self.client.post(url, {"alliance": other.pk}).status_code, 302)
        self.assertNotEqual(WrappedConfiguration.get_solo().alliance, other)

    def test_lists_the_years_and_switches_them(self):
        SnapshotMonth.objects.create(year=2025, month=12, rows=1)
        url = reverse("eos_wrapped:toggle_year", args=[2027])
        with mock.patch("eos_wrapped.views.timezone.now", return_value=datetime(2027, 1, 2, tzinfo=dt_timezone.utc)):
            response = self.page()
            self.assertEqual(response.context["years"], [(2027, 0, False), (2026, 0, True), (2025, 1, False)])
            self.assertContains(response, f'action="{url}"')
            # the navbar stays on the open year
            self.assertContains(response, reverse("eos_wrapped:ranking", args=[2026]))

            self.client.post(url)
            self.assertEqual(self.page().context["years"][0], (2027, 0, True))
            self.client.post(url)
            self.assertEqual(self.page().context["years"][0], (2027, 0, False))

            # neither built nor running: no year to open
            self.assertEqual(self.client.post(reverse("eos_wrapped:toggle_year", args=[2030])).status_code, 404)

    def test_switching_a_year_needs_post_and_the_permission(self):
        url = reverse("eos_wrapped:toggle_year", args=[2026])
        self.assertEqual(self.client.get(url).status_code, 405)

        reader, _ = create_main("reader", 7)
        reader.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
        self.client.force_login(reader)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertTrue(ActiveYear.objects.filter(year=2026).exists())

    def test_the_ticked_rankings_are_public_and_the_others_not(self):
        url = reverse("eos_wrapped:set_public_rankings")
        PublicRanking.objects.create(key="missions")
        PublicRanking.objects.create(key="pvp_kills")

        self.client.post(url, {"public": ["pvp_kills", "active_day", "no_such_key"]})
        self.assertEqual(set(PublicRanking.objects.values_list("key", flat=True)), {"pvp_kills", "active_day"})
        response = self.page()
        self.assertContains(response, 'name="public"', count=len(reviews.LABELS))
        self.assertEqual(
            set(re.findall(r'value="(\w+)" id="public-\w+" checked', response.content.decode())),
            {"pvp_kills", "active_day"},
        )

        # no box ticked sends no field at all
        self.client.post(url)
        self.assertFalse(PublicRanking.objects.exists())

    def test_each_public_ranking_says_whether_it_counts_one_character_or_all(self):
        response = self.page()
        single = reviews.SINGLE_CHARACTER & reviews.LABELS.keys()
        self.assertTrue(single)
        self.assertContains(response, 'title="Single character"', count=len(single))
        self.assertContains(response, 'title="All characters together"', count=len(reviews.LABELS) - len(single))
        self.assertContains(response, "eos_wrapped/tooltips")
        content = response.content.decode()
        # the icon of its own row
        self.assertIn("Single character", content.split('id="public-skill_gain"')[1].split("form-check-input")[0])

    def test_public_rankings_need_post_and_the_permission(self):
        url = reverse("eos_wrapped:set_public_rankings")
        self.assertEqual(self.client.get(url).status_code, 405)

        reader, _ = create_main("reader", 7)
        reader.user_permissions.add(Permission.objects.get(codename="basic_access", content_type__app_label="eos_wrapped"))
        self.client.force_login(reader)
        self.assertEqual(self.client.post(url, {"public": "pvp_kills"}).status_code, 302)
        self.assertFalse(PublicRanking.objects.exists())


class DottedTests(TestCase):
    def test_groups_whole_numbers_with_dots_in_every_language(self):
        for language in ("en", "de"):
            with translation.override(language):
                self.assertEqual(
                    [dotted(v) for v in (1234567, Decimal("2499.5"), -1000, 0, None, "")],
                    ["1.234.567", "2.500", "-1.000", "0", "", ""],
                )
