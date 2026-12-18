import itertools
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest import mock

import requests

from aa_contacts.models import AllianceContact
from allianceauth.authentication.models import CharacterOwnership
from allianceauth.eveonline.models import EveAllianceInfo, EveCharacter
from corptools.models import (
    CharacterAsset,
    CharacterAudit,
    CharacterBountyEvent,
    CharacterBountyStat,
    CharacterIndustryJob,
    CharacterMarketOrder,
    CharacterMiningLedger,
    CharacterWalletJournalEntry,
    Contract,
    ContractItem,
    EveLocation,
    EveName,
    Implant,
    JumpClone,
    SkillTotalHistory,
)
from eve_sde.models import ItemCategory, ItemGroup, ItemType, SolarSystem
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from eos_wrapped.models import OrePrice, SnapshotMonth, Stat, WrappedConfiguration, ZkillKill
from eos_wrapped.snapshot import PLEX_TYPE_ID, build_month, data_basis, item_prices, update_ore_prices

ALLIANCE_ID = 99000001
OTHER_ALLIANCE_ID = 99000002

entry_ids = itertools.count(1)


def create_character(user, character_id, alliance_id=ALLIANCE_ID):
    character = EveCharacter.objects.create(
        character_id=character_id,
        character_name=f"Character {character_id}",
        corporation_id=98000001,
        corporation_name="Corp",
        corporation_ticker="CORP",
        alliance_id=alliance_id,
    )
    CharacterOwnership.objects.create(character=character, user=user, owner_hash=f"hash-{character_id}")
    return CharacterAudit.objects.create(character=character)


def create_main(username, character_id, alliance_id=ALLIANCE_ID):
    # no password: tests never log in with one, and hashing costs ~0.2 s
    user = User.objects.create_user(username)
    audit = create_character(user, character_id, alliance_id)
    user.profile.main_character = audit.character
    user.profile.save()
    return user, audit


def add_entry(audit, amount, ref_type="bounty_prizes", date=datetime(2026, 5, 10, tzinfo=timezone.utc)):
    return CharacterWalletJournalEntry.objects.create(
        character=audit, amount=amount, date=date, description="", entry_id=next(entry_ids), ref_type=ref_type
    )


def stats(metric="isk_earned", **filters):
    return sorted(
        Stat.objects.filter(metric=metric, **filters).values_list("user__username", "character_id", "item_name", "value")
    )


# The solo cache is the instance's Redis, shared with the running Auth: a
# test would put its alliance into the live configuration, and read the
# live one instead of its own.
@override_settings(SOLO_CACHE=None)
class SnapshotTestCase(TestCase):
    def setUp(self):
        config = WrappedConfiguration.get_solo()
        config.alliance = EveAllianceInfo.objects.create(
            alliance_id=ALLIANCE_ID, alliance_name="Alliance", alliance_ticker="ALLY"
        )
        config.save()
        self.user, self.main = create_main("pilot", 1)
        # building the running month asks ESI for prices: no test may reach the network
        patcher = mock.patch("eos_wrapped.snapshot.item_prices", return_value=None)
        self.item_prices = patcher.start()
        self.addCleanup(patcher.stop)


class IskEarnedTest(SnapshotTestCase):
    def test_sums_positive_amounts_per_character_and_ref_type(self):
        add_entry(self.main, 100)
        add_entry(self.main, 50.6)
        add_entry(self.main, 30, "market_transaction")
        add_entry(self.main, -40)

        build_month(2026, 5)

        self.assertEqual(stats(), [("pilot", 1, "bounty_prizes", 151), ("pilot", 1, "market_transaction", 30)])

    def test_leaves_out_transfers(self):
        add_entry(self.main, 100, "player_donation")
        add_entry(self.main, 100, "corporation_account_withdrawal")
        add_entry(self.main, 100, "gm_cash_transfer")
        add_entry(self.main, -100, "gm_cash_transfer")

        build_month(2026, 5)

        self.assertFalse(Stat.objects.exists())

    def test_counts_alts_outside_the_alliance_for_their_main(self):
        alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)
        add_entry(alt, 100)

        build_month(2026, 5)

        self.assertEqual(stats(), [("pilot", 2, "bounty_prizes", 100)])

    def test_leaves_out_mains_without_a_character_in_the_alliance(self):
        _, outsider = create_main("outsider", 3, OTHER_ALLIANCE_ID)
        add_entry(outsider, 100)

        build_month(2026, 5)

        self.assertFalse(Stat.objects.exists())

    def test_leaves_out_users_without_a_main(self):
        user = User.objects.create_user("no-main")
        add_entry(create_character(user, 4), 100)

        build_month(2026, 5)

        self.assertFalse(Stat.objects.exists())

    def test_nothing_without_a_configured_alliance(self):
        config = WrappedConfiguration.get_solo()
        config.alliance = None
        config.save()  # update() would bypass the solo cache
        add_entry(self.main, 100)

        build_month(2026, 5)

        self.assertFalse(Stat.objects.exists())

    def test_takes_only_the_month(self):
        add_entry(self.main, 1, date=datetime(2026, 11, 30, 23, 59, 59, tzinfo=timezone.utc))
        add_entry(self.main, 10, date=datetime(2026, 12, 1, tzinfo=timezone.utc))
        add_entry(self.main, 20, date=datetime(2026, 12, 31, 23, 59, 59, tzinfo=timezone.utc))
        add_entry(self.main, 300, date=datetime(2027, 1, 1, tzinfo=timezone.utc))

        build_month(2026, 12)

        self.assertEqual(stats(year=2026, month=12), [("pilot", 1, "bounty_prizes", 30)])

    def test_rebuild_replaces_only_its_month(self):
        add_entry(self.main, 100)
        add_entry(self.main, 7, date=datetime(2026, 4, 10, tzinfo=timezone.utc))
        build_month(2026, 4)
        build_month(2026, 5)
        add_entry(self.main, 5)

        build_month(2026, 5)

        self.assertEqual(stats(month=5), [("pilot", 1, "bounty_prizes", 105)])
        self.assertEqual(stats(month=4), [("pilot", 1, "bounty_prizes", 7)])


class IskSpentTest(SnapshotTestCase):
    def test_sums_negative_amounts_per_ref_type_as_positive_values(self):
        add_entry(self.main, -40, "market_transaction")
        add_entry(self.main, -60, "market_transaction")
        add_entry(self.main, 500, "market_transaction")
        add_entry(self.main, -100, "player_donation")

        build_month(2026, 5)

        self.assertEqual(stats("isk_spent"), [("pilot", 1, "market_transaction", 100)])


class IskCategoriesTest(SnapshotTestCase):
    def test_sums_the_ref_types_of_each_category_per_character(self):
        alt = create_character(self.user, 2)
        add_entry(self.main, 100, "bounty_prizes")
        add_entry(self.main, 30, "ess_escrow_transfer")
        add_entry(alt, 7, "bounty_prizes")
        add_entry(self.main, 50, "agent_mission_reward")
        add_entry(self.main, 5, "agent_mission_time_bonus_reward")
        add_entry(self.main, 9, "daily_goal_payouts")

        build_month(2026, 5)

        self.assertEqual(stats("ratting_isk"), [("pilot", 1, "", 130), ("pilot", 2, "", 7)])
        self.assertEqual(stats("mission_isk"), [("pilot", 1, "", 55)])
        self.assertEqual(stats("daily_goal_isk"), [("pilot", 1, "", 9)])


class CountsTest(SnapshotTestCase):
    def test_counts_journal_rows_per_event(self):
        for _ in range(2):
            add_entry(self.main, 50, "agent_mission_reward")
            add_entry(self.main, 5, "agent_mission_time_bonus_reward")
        add_entry(self.main, 9, "daily_goal_payouts")
        for _ in range(3):
            add_entry(self.main, -1000, "structure_gate_jump")

        build_month(2026, 5)

        self.assertEqual(stats("missions"), [("pilot", 1, "", 2)])
        self.assertEqual(stats("daily_goals"), [("pilot", 1, "", 1)])
        self.assertEqual(stats("ansiblex_jumps"), [("pilot", 1, "", 3)])
        self.assertEqual(stats("isk_spent"), [("pilot", 1, "structure_gate_jump", 3000)])


class AnsiblexRoutesTest(SnapshotTestCase):
    def jump(self, audit, gate_id, **kwargs):
        entry = add_entry(audit, -1000, "structure_gate_jump", **kwargs)
        entry.context_id = gate_id
        entry.save()

    def test_counts_both_directions_as_one_route_and_leaves_out_gates_without_a_usable_name(self):
        EveLocation.objects.create(location_id=1001, location_name="WT-2J9 » R-ARKN - Gate of Gloriae MK. II")
        EveLocation.objects.create(location_id=1002, location_name="R-ARKN » WT-2J9 - Gate of Gloriae MK. II")
        EveLocation.objects.create(location_id=1003, location_name="Renamed")
        alt = create_character(self.user, 2)
        for gate_id in (1001, 1001, 1002, 1003, 1004, None):
            self.jump(self.main, gate_id)
        self.jump(alt, 1001)
        self.jump(self.main, 1001, date=datetime(2026, 6, 1, tzinfo=timezone.utc))

        build_month(2026, 5)

        self.assertEqual(
            stats("ansiblex_routes"), [("pilot", 1, "R-ARKN ↔ WT-2J9", 3), ("pilot", 2, "R-ARKN ↔ WT-2J9", 1)]
        )
        self.assertEqual(stats("ansiblex_jumps"), [("pilot", 1, "", 6), ("pilot", 2, "", 1)])


MAY = datetime(2026, 5, 10, tzinfo=timezone.utc)
JUNE = datetime(2026, 6, 1, tzinfo=timezone.utc)


class MiningTest(SnapshotTestCase):
    def mine(self, audit, ore, quantity, day=date(2026, 5, 10)):
        CharacterMiningLedger.objects.create(
            id=f"{day}-{ore.id}-{audit.pk}-{quantity}",
            character=audit,
            date=day,
            type_name=ore,
            system=self.system,
            quantity=quantity,
        )

    def setUp(self):
        super().setUp()
        self.system = SolarSystem.objects.create(id=30000001, name="System")

    def test_sums_quantity_per_ore_type_within_the_month(self):
        veldspar = ItemType.objects.create(id=1230, name="Veldspar")
        scordite = ItemType.objects.create(id=1228, name="Scordite")
        self.mine(self.main, veldspar, 100)
        self.mine(self.main, veldspar, 50, date(2026, 5, 31))
        self.mine(self.main, scordite, 7)
        self.mine(self.main, veldspar, 1000, date(2026, 6, 1))

        build_month(2026, 5)

        self.assertEqual(
            sorted(Stat.objects.filter(metric="mining").values_list("item_id", "item_name", "value")),
            [(1228, "Scordite", 7), (1230, "Veldspar", 150)],
        )


class IndustryTest(SnapshotTestCase):
    job_ids = itertools.count(1)

    def job(self, activity_id, runs, product_type_id=34, status="delivered", end_date=MAY, blueprint_type_id=1):
        CharacterIndustryJob.objects.create(
            character=self.main,
            activity_id=activity_id,
            blueprint_id=1,
            blueprint_location_id=1,
            blueprint_type_id=blueprint_type_id,
            blueprint_type_name=ItemType.objects.get_or_create(id=blueprint_type_id, defaults={"name": f"Type {blueprint_type_id}"})[0],
            duration=60,
            end_date=end_date,
            facility_id=1,
            installer_id=1,
            job_id=next(self.job_ids),
            output_location_id=1,
            product_type_id=product_type_id,
            product_type_name=ItemType.objects.get_or_create(id=product_type_id, defaults={"name": f"Type {product_type_id}"})[0],
            runs=runs,
            start_date=end_date,
            station_id=1,
            status=status,
        )

    def values(self, metric):
        return sorted(Stat.objects.filter(metric=metric).values_list("item_id", "item_name", "value"))

    def test_jobs_and_runs_per_activity_without_cancelled_jobs(self):
        self.job(1, 10)
        self.job(1, 5)
        self.job(8, 3)
        self.job(1, 100, status="cancelled")
        self.job(1, 100, status="reverted")
        self.job(1, 100, end_date=JUNE)

        build_month(2026, 5)

        self.assertEqual(self.values("manufacturing_jobs"), [(1, "", 2)])
        self.assertEqual(self.values("manufacturing_runs"), [(1, "", 15)])
        self.assertEqual(self.values("science_jobs"), [(8, "", 1)])
        self.assertEqual(self.values("science_runs"), [(8, "", 3)])

    def test_both_activity_ids_of_reactions_count_as_reactions(self):
        self.job(9, 4)
        self.job(11, 2)

        build_month(2026, 5)

        self.assertEqual(self.values("reaction_jobs"), [(9, "", 1), (11, "", 1)])
        self.assertEqual(self.values("reaction_runs"), [(9, "", 4), (11, "", 2)])
        self.assertEqual(self.values("manufacturing_runs") + self.values("science_runs"), [])

    def test_runs_per_product_and_for_research_per_blueprint(self):
        self.job(1, 10, 34)
        self.job(1, 5, 34)
        self.job(11, 2, 16670)
        # invention: the blueprint it starts from, not the one it makes
        self.job(8, 3, 999, blueprint_type_id=691)
        self.job(5, 4, 691, blueprint_type_id=691)

        build_month(2026, 5)

        self.assertEqual(self.values("manufacturing_products"), [(34, "Type 34", 15)])
        self.assertEqual(self.values("reaction_products"), [(16670, "Type 16670", 2)])
        # a row per activity, added up by the page
        self.assertEqual(self.values("science_blueprints"), [(691, "Type 691", 3), (691, "Type 691", 4)])


class ContractTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.name = EveName.objects.create(eve_id=1, name="Someone", category="character")
        self.alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)

    def contract(self, audit, contract_id, contract_type="item_exchange", status="finished", completed=MAY, **isk):
        Contract.objects.create(
            id=f"{audit.pk}-{contract_id}",
            contract_id=contract_id,
            character=audit,
            acceptor_id=1,
            acceptor_name=self.name,
            assignee_id=1,
            assignee_name=self.name,
            issuer_id=1,
            issuer_name=self.name,
            issuer_corporation_id=1,
            issuer_corporation_name=self.name,
            for_corporation=False,
            date_expired=completed,
            date_issued=completed,
            date_completed=completed,
            status=status,
            contract_type=contract_type,
            availability="personal",
            title="",
            **isk,
        )

    def test_counts_a_contract_once_per_main_on_the_main(self):
        # between two alts of one player: on both characters
        self.contract(self.main, 1, price=100)
        self.contract(self.alt, 1, price=100)
        self.contract(self.alt, 2, price=50)
        self.contract(self.alt, 3, "courier", reward=7)
        self.contract(self.alt, 4, status="outstanding", price=1000)
        self.contract(self.alt, 5, completed=JUNE, price=1000)

        build_month(2026, 5)

        self.assertEqual(stats("contracts"), [("pilot", 1, "courier", 1), ("pilot", 1, "item_exchange", 2)])
        self.assertEqual(stats("contract_isk"), [("pilot", 1, "courier", 7), ("pilot", 1, "item_exchange", 150)])


class SkillsTest(SnapshotTestCase):
    def history(self, audit, total_sp, unallocated_sp, at):
        entry = SkillTotalHistory.objects.create(character=audit, total_sp=total_sp, unallocated_sp=unallocated_sp)
        # date is auto_now: create() would stamp today
        SkillTotalHistory.objects.filter(pk=entry.pk).update(date=at)

    def test_stores_the_last_total_of_the_month_with_unallocated_sp(self):
        idle = create_character(self.user, 2)
        self.history(self.main, 1_000, 0, datetime(2026, 5, 31, 23, tzinfo=timezone.utc))
        self.history(self.main, 900, 50, datetime(2026, 5, 2, tzinfo=timezone.utc))
        self.history(self.main, 5_000, 0, JUNE)
        self.history(idle, 7_000, 0, datetime(2026, 4, 30, tzinfo=timezone.utc))

        build_month(2026, 5)

        self.assertEqual(stats("skill_points"), [("pilot", 1, "", 1_000)])

    def test_counts_unallocated_sp(self):
        self.history(self.main, 1_000, 200, MAY)

        build_month(2026, 5)

        self.assertEqual(stats("skill_points"), [("pilot", 1, "", 1_200)])


class NpcKillsTest(SnapshotTestCase):
    def bounty(self, audit, kills, date=MAY, amount=100):
        event = CharacterBountyEvent.objects.create(entry=add_entry(audit, amount, date=date), message="")
        for npc, qty in kills:
            CharacterBountyStat.objects.create(event=event, type_name=npc, qty=qty)

    def test_sums_kills_per_npc_type_within_the_month(self):
        alt = create_character(self.user, 2)
        serpentis = ItemType.objects.create(id=23, name="Serpentis")
        angel = ItemType.objects.create(id=24, name="Angel")
        self.bounty(self.main, [(serpentis, 3), (angel, 1)])
        self.bounty(self.main, [(serpentis, 2)])
        self.bounty(alt, [(angel, 4)])
        self.bounty(self.main, [(serpentis, 100)], JUNE)

        build_month(2026, 5)

        self.assertEqual(
            sorted(Stat.objects.filter(metric="npc_kills").values_list("character_id", "item_id", "item_name", "value")),
            [(1, 23, "Serpentis", 5), (1, 24, "Angel", 1), (2, 24, "Angel", 4)],
        )


class NpcRecordsTest(SnapshotTestCase):
    bounty = NpcKillsTest.bounty

    def setUp(self):
        super().setUp()
        self.alt = create_character(self.user, 2)
        self.serpentis = ItemType.objects.create(id=23, name="Serpentis")

    def records(self, metric):
        return sorted(Stat.objects.filter(metric=metric).values_list("character_id", "item_id", "value"))

    def test_best_day_adds_up_the_alts_on_the_main_and_a_tie_keeps_the_earlier_day(self):
        self.bounty(self.main, [(self.serpentis, 5)], datetime(2026, 5, 10, 0, 5, tzinfo=timezone.utc))
        self.bounty(self.alt, [(self.serpentis, 4)], datetime(2026, 5, 10, 23, 55, tzinfo=timezone.utc))
        self.bounty(self.main, [(self.serpentis, 8)], datetime(2026, 5, 11, tzinfo=timezone.utc))
        self.bounty(self.main, [(self.serpentis, 9)], datetime(2026, 5, 12, tzinfo=timezone.utc))
        self.bounty(self.main, [(self.serpentis, 100)], JUNE)

        build_month(2026, 5)

        self.assertEqual(self.records("npc_best_day"), [(1, 10, 9)])

    def test_biggest_tick_per_character_in_kills_and_isk(self):
        angel = ItemType.objects.create(id=24, name="Angel")
        self.bounty(self.main, [(self.serpentis, 3), (angel, 2)], datetime(2026, 5, 10, tzinfo=timezone.utc), 500)
        self.bounty(self.main, [(self.serpentis, 4)], datetime(2026, 5, 11, tzinfo=timezone.utc), 900)
        self.bounty(self.alt, [(angel, 6)], datetime(2026, 5, 12, tzinfo=timezone.utc), 100)
        # a later tie keeps the earlier day
        self.bounty(self.alt, [(angel, 6)], datetime(2026, 5, 13, tzinfo=timezone.utc), 100)
        # ESS payouts are not part of a tick
        add_entry(self.main, 5000, "ess_escrow_transfer", datetime(2026, 5, 14, tzinfo=timezone.utc))

        build_month(2026, 5)

        self.assertEqual(self.records("npc_biggest_tick_kills"), [(1, 10, 5), (2, 12, 6)])
        self.assertEqual(self.records("npc_biggest_tick_isk"), [(1, 11, 900), (2, 12, 100)])


class PvpTest(SnapshotTestCase):
    def kill(self, character_id, killmail_id, is_loss=False, value=100, ship=587, weapon=2873, at=MAY, victim=None, solo=None):
        ZkillKill.objects.create(
            killmail_id=killmail_id,
            killmail_hash="h",
            character_id=character_id,
            is_loss=is_loss,
            killed_at=at,
            value=value,
            ship_type_id=ship,
            weapon_type_id=None if is_loss else weapon,
            victim_ship_type_id=victim,
            solo=solo,
        )

    def setUp(self):
        super().setUp()
        create_character(self.user, 2, OTHER_ALLIANCE_ID)
        ItemType.objects.create(id=587, name="Rifter")
        ItemType.objects.create(id=2873, name="Autocannon")
        ItemType.objects.create(id=0, name="#System")

    def test_counts_a_killmail_once_per_main_on_the_main(self):
        # both alts on one kill, in the same ship
        self.kill(1, 10, value=500)
        self.kill(2, 10, value=500)
        self.kill(2, 11, value=300, ship=670)
        self.kill(2, 12, is_loss=True, value=40)
        self.kill(1, 13, value=9999, at=JUNE)
        # not one of ours
        self.kill(3, 14, value=9999)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_kills"), [("pilot", 1, "", 2)])
        self.assertEqual(stats("pvp_isk_destroyed"), [("pilot", 1, "", 800)])
        self.assertEqual(stats("pvp_losses"), [("pilot", 1, "", 1)])
        self.assertEqual(stats("pvp_isk_lost"), [("pilot", 1, "", 40)])
        self.assertEqual(stats("pvp_ships"), [("pilot", 1, "", 1), ("pilot", 1, "Rifter", 1)])
        self.assertEqual(stats("pvp_weapons"), [("pilot", 1, "Autocannon", 2)])

    def victim(self, killmail_id, character=0, corporation=0, alliance=0):
        ZkillKill.objects.filter(killmail_id=killmail_id).update(
            victim_character_id=character, victim_corporation_id=corporation, victim_alliance_id=alliance
        )

    def contacts(self, alliance, *contacts):
        AllianceContact.objects.bulk_create(
            AllianceContact(alliance=alliance, contact_type=kind, contact_id=contact_id, standing=standing)
            for kind, contact_id, standing in contacts
        )

    def test_leaves_out_kills_of_blues_everywhere_but_keeps_losses_to_them(self):
        self.contacts(WrappedConfiguration.get_solo().alliance, ("alliance", 500, 0.2))
        self.kill(1, 10, value=900, solo=True)
        self.victim(10, 7, 70, 500)
        self.kill(1, 11, value=30)
        self.victim(11, 8, 80, 600)
        # the victim of a loss is the pilot, in the own alliance
        self.kill(1, 12, is_loss=True, value=40)
        self.victim(12, 1, 98000001, ALLIANCE_ID)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_kills"), [("pilot", 1, "", 1)])
        self.assertEqual(stats("pvp_isk_destroyed"), [("pilot", 1, "", 30)])
        self.assertEqual(stats("pvp_biggest_kill"), [("pilot", 1, "", 30)])
        self.assertEqual(stats("pvp_ships"), [("pilot", 1, "Rifter", 1)])
        self.assertEqual(stats("pvp_weapons"), [("pilot", 1, "Autocannon", 1)])
        self.assertEqual(stats("pvp_solo_kills"), [])
        self.assertEqual(stats("pvp_losses"), [("pilot", 1, "", 1)])

    def test_the_contact_closest_to_the_pilot_decides(self):
        other = EveAllianceInfo.objects.create(
            alliance_id=OTHER_ALLIANCE_ID, alliance_name="Other", alliance_ticker="OTHER"
        )
        # the contacts of another alliance do not matter
        self.contacts(other, ("alliance", 600, 10))
        self.contacts(
            WrappedConfiguration.get_solo().alliance,
            ("alliance", 500, 10), ("corporation", 71, -5), ("corporation", 72, 0), ("character", 9, 5), ("character", 6, -10),
        )
        for killmail_id, victim, counts in (
            (10, (7, 70, 500), False),
            (11, (7, 71, 500), True),
            (12, (7, 72, 500), True),
            (13, (9, 71, 500), False),
            (14, (7, 70, 600), True),
            (15, (7, 70, 0), True),
            # the own alliance has no contact for itself
            (16, (7, 70, ALLIANCE_ID), False),
            (17, (6, 70, ALLIANCE_ID), True),
        ):
            with self.subTest(victim=victim):
                ZkillKill.objects.all().delete()
                self.kill(1, killmail_id)
                self.victim(killmail_id, *victim)
                build_month(2026, 5)
                self.assertEqual(len(stats("pvp_kills")), counts)

    def test_without_aa_contacts_only_the_own_alliance_is_blue(self):
        self.contacts(WrappedConfiguration.get_solo().alliance, ("alliance", 500, 10))
        self.kill(1, 10)
        self.victim(10, 7, 70, 500)
        self.kill(1, 11)
        self.victim(11, 7, 70, ALLIANCE_ID)

        with mock.patch("eos_wrapped.snapshot.apps.is_installed", return_value=False):
            build_month(2026, 5)

        self.assertEqual(stats("pvp_kills"), [("pilot", 1, "", 1)])

    def test_counts_solo_kills_of_all_alts_but_no_solo_losses(self):
        self.kill(1, 10, solo=True)
        self.kill(2, 11, solo=True)
        self.kill(1, 12, solo=False)
        # fetched before it was stored
        self.kill(1, 13)
        self.kill(1, 14, is_loss=True, solo=True)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_solo_kills"), [("pilot", 1, "", 2)])
        self.assertEqual(stats("pvp_kills"), [("pilot", 1, "", 4)])

    def test_keeps_the_biggest_kill_and_loss_with_the_victim_ship_on_the_main(self):
        ships = ItemGroup.objects.create(id=540, name="Command Ship", category=ItemCategory.objects.create(id=6, name="Ship"))
        ItemType.objects.create(id=670, name="Capsule", group=ships)
        ItemType.objects.create(id=24690, name="Vulture", group=ships)
        self.kill(1, 10, value=500, victim=670)
        self.kill(2, 11, value=900, victim=24690)
        self.kill(2, 12, is_loss=True, value=40, victim=587)
        self.kill(1, 13, is_loss=True, value=60, victim=587)
        # fetched before the victim's ship was stored
        self.kill(1, 14, is_loss=True, value=30)
        self.kill(1, 15, value=9999, at=JUNE, victim=670)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_biggest_kill"), [("pilot", 1, "Vulture", 900)])
        # the ranking tells by it who was on the same kill, and both link to zKillboard
        self.assertEqual(
            dict(Stat.objects.exclude(killmail_id=0).values_list("metric", "killmail_id")),
            {"pvp_biggest_kill": 11, "pvp_biggest_loss": 13},
        )
        self.assertEqual(stats("pvp_biggest_loss"), [("pilot", 1, "Rifter", 60)])

    def test_the_biggest_kill_is_a_ship_not_a_structure(self):
        ships = ItemGroup.objects.create(id=25, name="Frigate", category=ItemCategory.objects.create(id=6, name="Ship"))
        citadels = ItemGroup.objects.create(id=1657, name="Citadel", category=ItemCategory.objects.create(id=65, name="Structure"))
        ItemType.objects.filter(id=587).update(group=ships)
        ItemType.objects.create(id=35832, name="Astrahus", group=citadels)
        self.kill(1, 10, value=900, victim=35832)
        self.kill(1, 11, value=50, victim=587)
        # a loss keeps whatever was lost
        self.kill(1, 12, is_loss=True, value=70, victim=35832)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_biggest_kill"), [("pilot", 1, "Rifter", 50)])
        self.assertEqual(stats("pvp_biggest_loss"), [("pilot", 1, "Astrahus", 70)])
        # the sums still count the structure
        self.assertEqual(stats("pvp_isk_destroyed"), [("pilot", 1, "", 950)])

    def test_a_victim_the_sde_does_not_know_still_counts_as_the_biggest_kill(self):
        self.kill(1, 10, value=50)
        self.kill(1, 11, value=90, victim=99999)

        build_month(2026, 5)

        self.assertEqual(stats("pvp_biggest_kill"), [("pilot", 1, "", 90)])

    def test_counts_the_ships_lost_per_type_over_all_alts_without_capsules_and_structures(self):
        ship = ItemCategory.objects.create(id=6, name="Ship")
        structure = ItemCategory.objects.create(id=65, name="Structure")
        ItemType.objects.filter(id=587).update(group=ItemGroup.objects.create(id=25, name="Frigate", category=ship))
        for type_id, name, group_id, category in (
            (3764, "Leviathan", 30, ship),
            (670, "Capsule", 29, ship),
            (672, "Caldari Shuttle", 31, ship),
            (601, "Ibis", 237, ship),
            (35832, "Astrahus", 1657, structure),
        ):
            group = ItemGroup.objects.create(id=group_id, name=name, category=category)
            ItemType.objects.create(id=type_id, name=name, group=group)
        for killmail_id, (character_id, victim) in enumerate(
            # 99999: not in the SDE, None: fetched before the ship was stored
            ((1, 587), (2, 587), (1, 3764), (1, 670), (1, 672), (1, 601), (1, 35832), (1, 99999), (1, None)),
            start=10,
        ):
            self.kill(character_id, killmail_id, is_loss=True, victim=victim)
        # a kill is no loss
        self.kill(1, 30, victim=587)

        build_month(2026, 5)

        self.assertCountEqual(stats("pvp_lost_ships"), [("pilot", 1, "Rifter", 2), ("pilot", 1, "Leviathan", 1)])


def at(day, hour, minute=0):
    return datetime(2026, 5, day, hour, minute, tzinfo=timezone.utc)


class ActivityTest(SnapshotTestCase):
    job_ids = IndustryTest.job_ids
    job = IndustryTest.job
    mine = MiningTest.mine

    def setUp(self):
        super().setUp()
        self.system = SolarSystem.objects.create(id=30000001, name="System")
        self.alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)

    def test_counts_active_hours_and_days_once_per_main(self):
        # Sunday 20:00: main ratting twice, alt buying - one hour
        add_entry(self.main, 100, date=at(10, 20, 10))
        add_entry(self.main, 100, date=at(10, 20, 40))
        add_entry(self.alt, -50, "market_transaction", date=at(10, 20, 50))
        # the next Sunday, same hour
        add_entry(self.main, 100, "agent_mission_reward", date=at(17, 20, 5))
        # Tuesday 21:00: the alt's kill
        ZkillKill.objects.create(
            killmail_id=1, killmail_hash="h", character_id=2, is_loss=False, value=1, killed_at=at(12, 21, 30)
        )
        # Wednesday 08:00: a job started
        self.job(1, 1, end_date=at(13, 8, 15))
        # Thursday: mining, no time of day
        self.mine(self.main, ItemType.objects.create(id=1230, name="Veldspar"), 10, date(2026, 5, 14))
        # these happen offline as well
        add_entry(self.alt, 500, "market_transaction", date=at(11, 3))
        add_entry(self.alt, -5, "transaction_tax", date=at(11, 4))
        add_entry(self.alt, 500, "player_donation", date=at(11, 5))
        add_entry(self.alt, 500, "contract_price", date=at(11, 6))
        add_entry(self.main, 100, date=JUNE)

        build_month(2026, 5)

        self.assertEqual(stats("active_days"), [("pilot", 1, "", 5)])
        self.assertEqual(stats("active_hours"), [("pilot", 1, "", 4)])
        self.assertEqual(
            sorted(Stat.objects.filter(metric="active_day").values_list("character_id", "item_id", "value")),
            [(1, 10, 1), (1, 12, 1), (1, 13, 1), (1, 14, 1), (1, 17, 1)],
        )
        self.assertEqual(
            sorted(Stat.objects.filter(metric="active_slot").values_list("item_id", "value")),
            [(1 * 24 + 21, 1), (2 * 24 + 8, 1), (6 * 24 + 20, 2)],
        )


class MarketTest(SnapshotTestCase):
    def trade(self, audit, amount, reason=None, ref_type="market_transaction", date=MAY):
        entry = add_entry(audit, amount, ref_type, date=date)
        entry.reason = reason
        entry.save()

    def test_keeps_the_biggest_sale_and_purchase_per_character_with_the_item(self):
        alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)
        self.trade(self.main, 500, "5x Tritanium @ 100.00 ISK")
        self.trade(self.main, 2000, "1x Rifter @ 2,000.00 ISK")
        self.trade(self.main, -300, "3x Pyerite @ 100.00 ISK", ref_type="market_escrow")
        self.trade(self.main, -400, "4x Mexallon @ 100.00 ISK", ref_type="market_escrow")
        # may be the ISK of an open buy order
        self.trade(self.main, -700, "", ref_type="market_escrow")
        self.trade(alt, 800, "")
        # not a single trade, or not in the month
        self.trade(self.main, 9999, "", ref_type="player_donation")
        self.trade(self.main, -9999, "", ref_type="contract_price")
        self.trade(self.main, 9999, "1x Raven @ 9,999.00 ISK", date=JUNE)

        build_month(2026, 5)

        self.assertEqual(stats("market_biggest_sale"), [("pilot", 1, "Rifter", 2000), ("pilot", 2, "", 800)])
        self.assertEqual(stats("market_biggest_buy"), [("pilot", 1, "4 × Mexallon", 400)])
        self.assertEqual(stats("market_bought"), [("pilot", 1, "", 700)])

    def test_the_biggest_trade_names_its_quantity_and_type(self):
        ItemType.objects.create(id=34, name="Tritanium", published=True)
        # an unpublished namesake has no icon
        ItemType.objects.create(id=35, name="Rifter", published=False)
        self.trade(self.main, 500, "1250000x Tritanium @ 0.01 ISK")
        self.trade(self.main, -300, "1x Rifter @ 300.00 ISK", ref_type="market_escrow")

        build_month(2026, 5)

        self.assertEqual(
            sorted(Stat.objects.filter(metric__startswith="market_biggest").values_list("metric", "item_id", "item_name")),
            [("market_biggest_buy", 0, "Rifter"), ("market_biggest_sale", 34, "1.250.000 × Tritanium")],
        )

    def test_escrow_coming_back_is_neither_income_nor_a_purchase(self):
        self.trade(self.main, 600, "", ref_type="market_escrow")
        self.trade(self.main, -900, "", ref_type="market_escrow")

        build_month(2026, 5)

        self.assertEqual(stats(), [])
        self.assertEqual(stats("market_bought"), [])
        self.assertEqual(stats("isk_spent"), [("pilot", 1, "market_escrow", 900)])


@mock.patch("eos_wrapped.snapshot.requests.get")
class OrePriceTest(TestCase):
    def setUp(self):
        user = User.objects.create_user("miner")
        for item_id in (1230, 16266):
            for month in (4, 5):
                Stat.objects.create(
                    user=user, year=2026, month=month, character_id=1, metric="mining", item_id=item_id, value=1
                )
        OrePrice.objects.create(type_id=16266, price=7)

    def prices(self):
        return dict(OrePrice.objects.values_list("type_id", "price"))

    def test_stores_the_jita_price_of_every_ore_mined_and_keeps_the_last_one_without_buyers(self, get):
        get.return_value.json.return_value = {
            "1230": {"buy": {"weightedAverage": "9.68"}},
            "16266": {"buy": {"weightedAverage": "0"}},
        }
        update_ore_prices()
        self.assertEqual(get.call_args.kwargs["params"]["types"], "1230,16266")
        self.assertEqual(self.prices(), {1230: Decimal("9.68"), 16266: 7})

    def test_a_failure_keeps_the_prices_and_does_not_stop_the_build(self, get):
        for answer in (requests.ConnectionError("down"), mock.Mock(**{"json.return_value": {"error": "no"}})):
            get.side_effect = [answer]
            with self.assertLogs("extensions.eos_wrapped.snapshot", "WARNING"):
                update_ore_prices()
            self.assertEqual(self.prices(), {16266: 7})

    def test_asks_for_nothing_before_anyone_mined(self, get):
        Stat.objects.all().delete()
        update_ore_prices()
        get.assert_not_called()


class SnapshotMonthTest(SnapshotTestCase):
    def test_records_rows_and_time_of_each_build(self):
        add_entry(self.main, 100)
        build_month(2026, 5)
        first = SnapshotMonth.objects.get(year=2026, month=5)

        add_entry(self.main, 100, "agent_mission_reward")
        build_month(2026, 5)

        again = SnapshotMonth.objects.get(year=2026, month=5)
        self.assertEqual(again.rows, Stat.objects.filter(year=2026, month=5).count())
        self.assertGreater(again.rows, first.rows)
        self.assertGreaterEqual(again.built_at, first.built_at)

    def test_a_build_is_current_and_has_taken_in_the_kills_that_came_before_it(self):
        SnapshotMonth.objects.create(year=2026, month=5, rows=0, late_kills=7)
        self.assertTrue(SnapshotMonth.objects.get().outdated)

        def arrives_meanwhile(*args):
            SnapshotMonth.objects.update(late_kills=9)
            return []

        with mock.patch("eos_wrapped.snapshot.pvp_stats", arrives_meanwhile):
            build_month(2026, 5)

        month = SnapshotMonth.objects.get()
        self.assertFalse(month.outdated)
        self.assertEqual(month.late_kills, 2)


class DataBasisTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)

    def kill(self, character_id, killmail_id, is_loss=False):
        ZkillKill.objects.create(
            killmail_id=killmail_id, killmail_hash="h", character_id=character_id, is_loss=is_loss, killed_at=MAY, value=1
        )

    def test_counts_what_a_closed_month_read_but_nothing_owned(self):
        add_entry(self.main, 100)
        add_entry(self.alt, -40, "market_escrow")
        add_entry(self.main, 999, date=JUNE)
        # both alts on one killmail: one killmail
        self.kill(1, 10)
        self.kill(2, 10)
        self.kill(2, 11, is_loss=True)
        self.kill(3, 12)

        build_month(2026, 5)

        self.assertEqual(
            SnapshotMonth.objects.get().sources,
            {
                "journal_entries": 2,
                "journal_isk": 140,
                "killmails": 2,
                "kills": 1,
                "losses": 1,
                "npc_kills": 0,
                "mining_entries": 0,
                "industry_jobs": 0,
                "contracts": 0,
                "mains": 1,
                "characters": 2,
            },
        )

    def test_counts_what_is_owned_with_the_running_month(self):
        blueprints = ItemGroup.objects.create(
            id=105, name="Frigate Blueprint", category=ItemCategory.objects.create(id=9, name="Blueprint")
        )
        ItemType.objects.create(id=691, name="Rifter Blueprint", group=blueprints)
        for audit, type_id in ((self.main, 587), (self.alt, 587), (self.alt, 691)):
            CharacterAsset.objects.create(
                character=audit, item_id=next(entry_ids), type_id=type_id, quantity=1, singleton=False,
                location_flag="Hangar", location_id=60003760, location_type="station",
            )
        now = datetime.now(timezone.utc)

        build_month(now.year, now.month)

        sources = SnapshotMonth.objects.get().sources
        self.assertEqual(
            {key: sources[key] for key in ("assets", "blueprints", "item_types", "market_orders", "implants")},
            {"assets": 3, "blueprints": 1, "item_types": 2, "market_orders": 0, "implants": 0},
        )

    def test_adds_up_the_months_and_takes_what_is_owned_from_the_latest(self):
        months = [
            {"killmails": 2, "mains": 3},
            {"killmails": 5, "mains": 4, "assets": 10},
            {"killmails": 1, "mains": 5},
        ]

        basis = data_basis(months)

        self.assertEqual((basis["killmails"], basis["mains"], basis["assets"]), (8, 5, 10))
        # no month of this version: unknown, not 0
        self.assertIsNone(basis["implants"])
        self.assertIsNone(data_basis([{}])["killmails"])


class NetWorthTest(SnapshotTestCase):
    def setUp(self):
        super().setUp()
        self.alt = create_character(self.user, 2, OTHER_ALLIANCE_ID)
        ships = ItemGroup.objects.create(id=25, name="Frigate", category=ItemCategory.objects.create(id=6, name="Ship"))
        implants = ItemGroup.objects.create(
            id=300, name="Cyberimplant", category=ItemCategory.objects.create(id=20, name="Implant")
        )
        self.rifter = ItemType.objects.create(id=587, name="Rifter", group=ships)
        self.implant = ItemType.objects.create(id=9899, name="Ocular Filter", group=implants)
        self.plex = ItemType.objects.create(id=PLEX_TYPE_ID, name="PLEX")
        self.name = EveName.objects.create(eve_id=1, name="Someone", category="character")
        self.item_prices.return_value = {587: 100, 9899: 1000, PLEX_TYPE_ID: 5_000_000}
        now = datetime.now(timezone.utc)
        self.year, self.month = now.year, now.month

    def asset(self, audit, type_id, quantity=1, **fields):
        CharacterAsset.objects.create(
            character=audit,
            item_id=next(entry_ids),
            type_id=type_id,
            quantity=quantity,
            singleton=False,
            location_flag="Hangar",
            location_id=60003760,
            location_type="station",
            **fields,
        )

    def order(self, audit, volume=0, escrow=None, is_buy_order=None, state="active", is_corporation=False):
        CharacterMarketOrder.objects.create(
            character=audit,
            order_id=next(entry_ids),
            duration=90,
            escrow=escrow,
            is_buy_order=is_buy_order,
            issued=MAY,
            location_id=60003760,
            price=1,
            order_range="station",
            region_id=10000002,
            type_id=self.rifter.id,
            volume_remain=volume,
            volume_total=volume,
            is_corporation=is_corporation,
            state=state,
        )

    def contract(self, audit, contract_id, issuer, status="outstanding"):
        contract = Contract.objects.create(
            id=f"{audit.pk}-{contract_id}",
            contract_id=contract_id,
            character=audit,
            acceptor_id=0,
            acceptor_name=self.name,
            assignee_id=1,
            assignee_name=self.name,
            issuer_id=issuer.character.character_id,
            issuer_name=self.name,
            issuer_corporation_id=1,
            issuer_corporation_name=self.name,
            for_corporation=False,
            date_expired=MAY,
            date_issued=MAY,
            status=status,
            contract_type="item_exchange",
            availability="personal",
            title="",
        )
        for quantity, raw_quantity in ((4, None), (9, -2)):
            ContractItem.objects.create(
                contract=contract,
                is_included=True,
                is_singleton=False,
                quantity=quantity,
                raw_quantity=raw_quantity,
                record_id=next(entry_ids),
                type_name=self.rifter,
            )

    def build(self):
        build_month(self.year, self.month)
        return stats("net_worth", year=self.year, month=self.month)

    def test_values_what_each_character_owns_now_by_category(self):
        self.main.balance = 1000
        self.main.save()
        self.asset(self.main, self.rifter.id, 2)
        # neither a blueprint copy nor PLEX
        self.asset(self.main, self.rifter.id, 5, blueprint_copy=True)
        self.asset(self.main, PLEX_TYPE_ID, 3)
        self.order(self.main, volume=3)
        self.order(self.main, escrow=50, is_buy_order=True)
        # not the corporation's order, nor one that ended
        self.order(self.main, volume=10, is_corporation=True)
        self.order(self.main, volume=10, state="expired")
        clone = JumpClone.objects.create(character=self.alt, jump_clone_id=0)
        Implant.objects.create(clone=clone, type_name=self.implant)
        # between two alts the contract is on both: only its issuer counts it, without the copy in it
        self.contract(self.alt, 1, issuer=self.alt)
        self.contract(self.main, 1, issuer=self.alt)
        self.contract(self.alt, 2, issuer=self.alt, status="finished")
        Stat.objects.create(user=self.user, year=self.year, month=self.month, character_id=1, metric="net_worth", value=1)

        self.assertEqual(
            self.build(),
            [
                ("pilot", 1, "Ship", 500),
                ("pilot", 1, "escrow", 50),
                ("pilot", 1, "wallet", 1000),
                ("pilot", 2, "Implant", 1000),
                ("pilot", 2, "Ship", 400),
            ],
        )
        self.assertEqual(
            stats("net_worth_items", year=self.year, month=self.month),
            [("pilot", 1, "Ocular Filter", 1000), ("pilot", 1, "Rifter", 900)],
        )

    def test_a_closed_month_keeps_its_net_worth_without_asking_esi(self):
        add_entry(self.main, 7)
        Stat.objects.create(user=self.user, year=2026, month=5, character_id=1, metric="net_worth", value=42)

        build_month(2026, 5)

        self.item_prices.assert_not_called()
        self.assertEqual(stats("net_worth", month=5), [("pilot", 1, "", 42)])
        self.assertEqual(stats(month=5), [("pilot", 1, "bounty_prizes", 7)])

    def test_the_running_month_keeps_its_last_value_when_esi_has_no_prices(self):
        self.item_prices.return_value = None
        self.asset(self.main, self.rifter.id)
        Stat.objects.create(user=self.user, year=self.year, month=self.month, character_id=1, metric="net_worth", value=42)

        self.assertEqual(self.build(), [("pilot", 1, "", 42)])


@mock.patch("eos_wrapped.snapshot.requests.get")
class ItemPricesTest(TestCase):
    def test_the_average_price_or_else_the_adjusted_one(self, get):
        get.return_value.json.return_value = [
            {"type_id": 1, "average_price": 2.5, "adjusted_price": 3},
            {"type_id": 2, "adjusted_price": 7},
            {"type_id": 3},
        ]
        self.assertEqual(item_prices(), {1: 2.5, 2: 7, 3: 0})

    def test_none_when_esi_fails(self, get):
        for answer in (requests.ConnectionError("down"), mock.Mock(**{"json.return_value": {"error": "no"}})):
            get.side_effect = [answer]
            with self.assertLogs("extensions.eos_wrapped.snapshot", "WARNING"):
                self.assertIsNone(item_prices())
