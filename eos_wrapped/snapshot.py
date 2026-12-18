import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

import requests
from corptools.models import (
    CharacterAsset,
    CharacterAudit,
    CharacterBountyStat,
    CharacterIndustryJob,
    CharacterMarketOrder,
    CharacterMiningLedger,
    CharacterWalletJournalEntry,
    Contract,
    ContractItem,
    EveLocation,
    Implant,
    SkillTotalHistory,
)
from eve_sde.models import ItemType

from django.apps import apps
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Abs, TruncDate, TruncHour

from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.hooks import get_extension_logger

from eos_wrapped.models import SNAPSHOT_FORMAT, OrePrice, SnapshotMonth, Stat, WrappedConfiguration, ZkillKill
from eos_wrapped.review import NET_WORTH, TOP, cache_ranking
from eos_wrapped.templatetags.eos_wrapped import dotted

logger = get_extension_logger(__name__)

# two builds of one month at once would store its rows twice; renewed per month,
# so a build killed by a worker restart blocks the next one for an hour at most
SNAPSHOT_LOCK_KEY = "eos_wrapped-build_snapshot"
SNAPSHOT_LOCK_TIMEOUT = 60 * 60

# the source of corptools' own prices; 60003760 = Jita 4-4
PRICES_URL = "https://market.fuzzwork.co.uk/aggregates/"
JITA = 60003760

# average and adjusted price of every type the market knows, no token needed
ESI_PRICES_URL = "https://esi.evetech.net/latest/markets/prices/"
# left out of the net worth by the user's choice (2026-12-17)
PLEX_TYPE_ID = 44992
# raw_quantity of a blueprint copy, which has no market price
BLUEPRINT_COPY = -2

SHIP_CATEGORY_ID = 6
BLUEPRINT_CATEGORY_ID = 9

# the data basis on the Status page: what happened in a month adds up over the year; what is
# owned is counted with the running month only (corptools keeps no history of it), and the
# latest month that counted it stands for the year
SOURCES_SUMMED = (
    "killmails", "kills", "losses", "journal_entries", "journal_isk",
    "npc_kills", "mining_entries", "industry_jobs", "contracts",
)
SOURCES_HELD = ("mains", "characters", "assets", "blueprints", "item_types", "market_orders", "implants")
# capsule, shuttle, corvette: ships to the SDE, but lost in passing, they would lead every list of losses
THROWAWAY_GROUP_IDS = (29, 31, 237)

# transfers, also between alts, would count the same ISK twice
TRANSFER_REF_TYPES = ("player_donation", "corporation_account_withdrawal", "gm_cash_transfer")

# the journal books purchases as market_escrow, never as market_transaction. Entries without
# the item corptools matched from ESI's transactions may be the ISK an open buy order holds
PURCHASE = Q(ref_type="market_escrow", amount__lt=0, reason__contains=" @ ")

# net payout per category; several ref_types may feed one metric
ISK_CATEGORIES = {
    "bounty_prizes": "ratting_isk",
    "ess_escrow_transfer": "ratting_isk",
    "agent_mission_reward": "mission_isk",
    "agent_mission_time_bonus_reward": "mission_isk",
    "daily_goal_payouts": "daily_goal_isk",
}

# one journal row per event
COUNTED = {
    "agent_mission_reward": "missions",
    "daily_goal_payouts": "daily_goals",
    "structure_gate_jump": "ansiblex_jumps",
}

# activity: income that arrives only while the pilot plays; sales, contracts
# and gifts arrive offline too
ACTIVE_INCOME = ("bounty_prizes", "agent_mission_reward", "agent_mission_time_bonus_reward", "daily_goal_payouts")
# spending is an action in game, except the sales tax charged when an order
# fills and ISK a GM takes back
PASSIVE_SPENDING = ("transaction_tax", "gm_cash_transfer")

# how the game names an Ansiblex: "R-ARKN » WT-2J9 - Gate of Gloriae"
ANSIBLEX_NAME = re.compile(r"(.+?) » (.+?) - ")

# metric prefix per activity id, everything else (research, copying, invention) is "science";
# reactions have two ids in the SDE
PRODUCING_ACTIVITIES = {1: "manufacturing", 9: "reaction", 11: "reaction"}
# a cancelled or reverted job produced nothing
UNFINISHED_JOB_STATUSES = ("cancelled", "reverted")

# every corptools source hangs off CharacterAudit -> EveCharacter
CHARACTER = "character__character__"
OWNED_BY = CHARACTER + "character_ownership__user__in"
USER_ID = CHARACTER + "character_ownership__user_id"
MAIN = CHARACTER + "character_ownership__user__profile__main_character__"
CHARACTER_ID = CHARACTER + "character_id"
CHARACTER_NAME = CHARACTER + "character_name"


def alliance_users():
    """Users with at least one character in the configured alliance now, several times with several."""
    alliance = WrappedConfiguration.get_solo().alliance
    if alliance is None:
        return User.objects.none()
    return User.objects.filter(character_ownerships__character__alliance_id=alliance.alliance_id)


def included_users():
    """Those of them with a main: they get a review."""
    return alliance_users().filter(profile__main_character__isnull=False).values("pk")


def journal_stats(users, start, end):
    """Every journal metric from one GROUP BY over the month."""
    rows = (
        CharacterWalletJournalEntry.objects.filter(
            **{OWNED_BY: users},
            date__gte=start,
            date__lt=end,
        )
        .exclude(ref_type__in=TRANSFER_REF_TYPES)
        .values(USER_ID, CHARACTER_ID, CHARACTER_NAME, "ref_type")
        .annotate(
            earned=Sum("amount", filter=Q(amount__gt=0)),
            spent=Sum("amount", filter=Q(amount__lt=0)),
            net=Sum("amount"),
            bought=Sum("amount", filter=PURCHASE),
            count=Count("pk"),
        )
    )
    categories = defaultdict(int)
    for row in rows:
        character = (row[USER_ID], row[CHARACTER_ID], row[CHARACTER_NAME])
        ref_type = row["ref_type"]
        # escrow coming back from a buy order is no income
        if row["earned"] and ref_type != "market_escrow":
            yield stat(character, "isk_earned", row["earned"], ref_type)
        if row["spent"]:
            yield stat(character, "isk_spent", -row["spent"], ref_type)
        if row["bought"]:
            yield stat(character, "market_bought", -row["bought"])
        if ref_type in COUNTED:
            yield stat(character, COUNTED[ref_type], row["count"])
        if ref_type in ISK_CATEGORIES:
            categories[character, ISK_CATEGORIES[ref_type]] += row["net"] or 0
    for (character, metric), value in categories.items():
        yield stat(character, metric, value)


def ansiblex_stats(users, start, end):
    """Jumps per route, both directions as one.

    The journal names the gate by its structure id only. corptools knows the
    names of the alliance's own gates and few others; a jump through an
    unknown one is in ansiblex_jumps but on no route.
    """
    rows = list(
        CharacterWalletJournalEntry.objects.filter(
            **{OWNED_BY: users}, date__gte=start, date__lt=end, ref_type="structure_gate_jump"
        )
        .values(USER_ID, CHARACTER_ID, CHARACTER_NAME, "context_id")
        .annotate(jumps=Count("pk"))
    )
    names = EveLocation.objects.filter(pk__in={row["context_id"] for row in rows} - {None})
    routes = {
        gate_id: " ↔ ".join(sorted(match.groups()))
        for gate_id, name in names.values_list("pk", "location_name")
        if (match := ANSIBLEX_NAME.match(name))
    }
    jumps = Counter()
    for row in rows:
        if route := routes.get(row["context_id"]):
            jumps[(row[USER_ID], row[CHARACTER_ID], row[CHARACTER_NAME]), route] += row["jumps"]
    for (character, route), count in jumps.items():
        yield stat(character, "ansiblex_routes", count, route)


def mining_stats(users, start, end):
    """Quantity per ore type; the page values it at today's price."""
    rows = (
        CharacterMiningLedger.objects.filter(**{OWNED_BY: users}, date__gte=start.date(), date__lt=end.date())
        .values(USER_ID, CHARACTER_ID, CHARACTER_NAME, "type_name_id", "type_name__name")
        .annotate(quantity=Sum("quantity"))
    )
    for row in rows:
        character = (row[USER_ID], row[CHARACTER_ID], row[CHARACTER_NAME])
        yield stat(character, "mining", row["quantity"], row["type_name__name"], row["type_name_id"])


def industry_stats(users, start, end):
    jobs = CharacterIndustryJob.objects.filter(**{OWNED_BY: users}, end_date__gte=start, end_date__lt=end).exclude(
        status__in=UNFINISHED_JOB_STATUSES
    )
    for row in jobs.values(USER_ID, CHARACTER_ID, CHARACTER_NAME, "activity_id").annotate(
        jobs=Count("pk"), runs=Sum("runs")
    ):
        character = (row[USER_ID], row[CHARACTER_ID], row[CHARACTER_NAME])
        kind = PRODUCING_ACTIVITIES.get(row["activity_id"], "science")
        yield stat(character, f"{kind}_jobs", row["jobs"], item_id=row["activity_id"])
        yield stat(character, f"{kind}_runs", row["runs"], item_id=row["activity_id"])
    for queryset, item, suffix in (
        (jobs.filter(activity_id__in=PRODUCING_ACTIVITIES), "product_type", "products"),
        # research makes no product: the blueprint worked on, for invention the one it starts from
        (jobs.exclude(activity_id__in=PRODUCING_ACTIVITIES), "blueprint_type", "blueprints"),
    ):
        for row in queryset.values(
            USER_ID, CHARACTER_ID, CHARACTER_NAME, "activity_id", f"{item}_id", f"{item}_name__name"
        ).annotate(runs=Sum("runs")):
            character = (row[USER_ID], row[CHARACTER_ID], row[CHARACTER_NAME])
            metric = f"{PRODUCING_ACTIVITIES.get(row['activity_id'], 'science')}_{suffix}"
            yield stat(character, metric, row["runs"], row[f"{item}_name__name"] or "", row[f"{item}_id"])


def contract_stats(users, start, end):
    """Count and ISK per contract type, once per main and stored on the main.

    A contract between two alts is on both of them; per main, contract_id
    makes it one.
    """
    contracts = (
        Contract.objects.filter(
            **{OWNED_BY: users}, status="finished", date_completed__gte=start, date_completed__lt=end
        )
        .values(USER_ID, MAIN + "character_id", MAIN + "character_name", "contract_id", "contract_type", "price", "reward")
        .distinct()
    )
    totals = defaultdict(lambda: [0, 0])
    for row in contracts:
        main = (row[USER_ID], row[MAIN + "character_id"], row[MAIN + "character_name"])
        total = totals[main, row["contract_type"]]
        total[0] += 1
        total[1] += (row["price"] or 0) + (row["reward"] or 0)
    for (main, contract_type), (count, isk) in totals.items():
        yield stat(main, "contracts", count, contract_type)
        yield stat(main, "contract_isk", isk, contract_type)


def skill_stats(users, start, end):
    """Each character's last skill-point total in the month.

    The page takes the year's gain as December minus the last total before
    the year, so the month before the year has to be built as well.
    """
    last = (
        SkillTotalHistory.objects.filter(character=OuterRef("pk"), date__gte=start, date__lt=end)
        .order_by("-date")
        .annotate(sp=F("total_sp") + F("unallocated_sp"))
        .values("sp")[:1]
    )
    rows = (
        CharacterAudit.objects.filter(character__character_ownership__user__in=users)
        .annotate(sp=Subquery(last))
        .exclude(sp=None)
        .values("character__character_ownership__user_id", "character__character_id", "character__character_name", "sp")
    )
    for row in rows:
        character = (
            row["character__character_ownership__user_id"],
            row["character__character_id"],
            row["character__character_name"],
        )
        yield stat(character, "skill_points", row["sp"])


def npc_stats(users, start, end):
    """NPCs killed per type, from the bounty messages."""
    entry = "event__entry__"
    rows = (
        CharacterBountyStat.objects.filter(
            **{entry + OWNED_BY: users}, **{entry + "date__gte": start, entry + "date__lt": end}
        )
        .values(entry + USER_ID, entry + CHARACTER_ID, entry + CHARACTER_NAME, "type_name_id", "type_name__name")
        .annotate(kills=Sum("qty"))
    )
    for row in rows:
        character = (row[entry + USER_ID], row[entry + CHARACTER_ID], row[entry + CHARACTER_NAME])
        yield stat(character, "npc_kills", row["kills"], row["type_name__name"], row["type_name_id"])


def npc_record_stats(users, start, end):
    """The best ratting day per main (its alts added up) and each character's biggest tick.

    A tick is one bounty payout: its kills, and its ISK without the ESS
    share, which arrives later as an entry of its own. item_id = day of the
    month.
    """
    entry = "event__entry__"
    bounties = CharacterBountyStat.objects.filter(
        **{entry + OWNED_BY: users}, **{entry + "date__gte": start, entry + "date__lt": end}
    )
    main = (entry + USER_ID, entry + MAIN + "character_id", entry + MAIN + "character_name")
    days = (
        bounties.annotate(day=TruncDate(entry + "date"))
        .values_list(*main, "day")
        .annotate(kills=Sum("qty"))
        .order_by("day")
    )
    yield from largest("npc_best_day", ((row[:3], row[4], row[3]) for row in days))
    character = (entry + USER_ID, entry + CHARACTER_ID, entry + CHARACTER_NAME)
    ticks = (
        bounties.values_list(*character, entry + "date", "event_id").annotate(kills=Sum("qty")).order_by(entry + "date")
    )
    yield from largest("npc_biggest_tick_kills", ((row[:3], row[5], row[3]) for row in ticks))
    payouts = (
        CharacterWalletJournalEntry.objects.filter(
            **{OWNED_BY: users}, ref_type="bounty_prizes", date__gte=start, date__lt=end
        )
        .values_list(USER_ID, CHARACTER_ID, CHARACTER_NAME, "amount", "date")
        .order_by("date")
    )
    yield from largest("npc_biggest_tick_isk", ((row[:3], row[3], row[4]) for row in payouts))


def largest(metric, rows):
    """The largest value per character or main, with its day of the month.

    The rows come in date order, so a tie keeps the earlier day.
    """
    best = {}
    for key, value, day in rows:
        if value > best.get(key, (0,))[0]:
            best[key] = value, day
    for key, (value, day) in best.items():
        yield stat(key, metric, value, item_id=day.day)


def mains_of(users):
    """character_id -> its main, for sources without a link to the character (zKillboard)."""
    owner = "character_ownership__user_id"
    main = "character_ownership__user__profile__main_character__"
    return {
        row[0]: row[1:]
        for row in EveCharacter.objects.filter(character_ownership__user__in=users).values_list(
            "character_id", owner, main + "character_id", main + "character_name"
        )
    }


def alliance_contacts():
    """{character, corporation or alliance id: standing} of the alliance's own contact list, as aa-contacts has it now."""
    if not apps.is_installed("aa_contacts"):
        return {}
    from aa_contacts.models import AllianceContact

    contacts = AllianceContact.objects.filter(alliance=WrappedConfiguration.get_solo().alliance)
    return dict(contacts.values_list("contact_id", "standing"))


def pvp_stats(users, start, end):
    """Kills and losses from zKillboard, once per main and stored on the main.

    Two alts on one killmail would count it twice; per main, killmail_id
    makes it one. Kills of blues do not count, losses to them do.
    """
    # an alliance is not in its own contact list
    alliance = WrappedConfiguration.get_solo().alliance
    standings = {alliance.alliance_id: 10, **alliance_contacts()} if alliance else {}
    mains = mains_of(users)
    kills = ZkillKill.objects.filter(character_id__in=mains, killed_at__gte=start, killed_at__lt=end).values_list(
        "character_id", "killmail_id", "is_loss", "solo", "value", "ship_type_id", "weapon_type_id",
        "victim_character_id", "victim_corporation_id", "victim_alliance_id", "victim_ship_type_id"
    )
    victims = ItemType.objects.filter(id__in={kill[-1] for kill in kills if kill[-1]})
    # a structure would outbid every ship; a victim the SDE does not know still counts
    not_ships = set(victims.exclude(group__category=SHIP_CATEGORY_ID).values_list("id", flat=True))
    real_ships = set(
        victims.filter(group__category=SHIP_CATEGORY_ID)
        .exclude(group__in=THROWAWAY_GROUP_IDS)
        .values_list("id", flat=True)
    )
    sides = {}
    flown = set()
    biggest = {}
    totals = defaultdict(int)
    for character_id, killmail_id, is_loss, solo, value, ship_type_id, weapon_type_id, *victim, victim_ship_type_id in kills:
        # as in the game: the contact closest to the pilot decides, character before corporation before alliance
        if not is_loss and next((standings[entity] for entity in victim if entity in standings), 0) > 0:
            continue
        main_character = mains[character_id]
        sides[main_character, killmail_id, is_loss] = value
        record = main_character, "pvp_biggest_loss" if is_loss else "pvp_biggest_kill"
        if value > biggest.get(record, (0,))[0] and (is_loss or victim_ship_type_id not in not_ships):
            biggest[record] = value, victim_ship_type_id or 0, killmail_id
        if is_loss:
            if victim_ship_type_id in real_ships:  # one victim per killmail: no alt can count it twice
                totals[main_character, "pvp_lost_ships", victim_ship_type_id] += 1
        else:
            if solo:  # one player on the killmail: no alt can count it twice
                totals[main_character, "pvp_solo_kills", 0] += 1
            flown.add((main_character, killmail_id, "pvp_ships", ship_type_id))
            flown.add((main_character, killmail_id, "pvp_weapons", weapon_type_id))
    for (main_character, _, is_loss), value in sides.items():
        side = "losses" if is_loss else "kills"
        totals[main_character, f"pvp_{side}", 0] += 1
        totals[main_character, f"pvp_isk_{'lost' if is_loss else 'destroyed'}", 0] += value
    for main_character, _, metric, type_id in flown:
        if type_id:
            totals[main_character, metric, type_id] += 1
    for (main_character, metric), (value, type_id, _) in biggest.items():
        totals[main_character, metric, type_id] = value
    # the sums carry type 0, which the SDE has too, as "#System"
    names = dict(ItemType.objects.filter(id__in={key[2] for key in totals if key[2]}).values_list("id", "name"))
    for (main_character, metric, type_id), value in totals.items():
        killmail_id = biggest.get((main_character, metric), (0, 0, 0))[2]
        yield stat(main_character, metric, value, names.get(type_id, ""), type_id, killmail_id)


def distinct(queryset, *fields):
    # a model's default ordering would end up in DISTINCT
    return queryset.values_list(*fields).order_by().distinct()


def activity_stats(users, start, end):
    """Active days and hours, once per main and stored on the main.

    An hour with two alts online is one hour. active_day marks each active
    day (item_id = day of the month), for the longest streak across months.
    active_slot counts the active
    hours per weekday and hour (EVE time), item_id = weekday * 24 + hour,
    Monday = 0; the page takes the largest as the favourite time.
    """
    main_key = (USER_ID, MAIN + "character_id", MAIN + "character_name")
    journal = CharacterWalletJournalEntry.objects.filter(**{OWNED_BY: users}, date__gte=start, date__lt=end).filter(
        Q(amount__lt=0) & ~Q(ref_type__in=PASSIVE_SPENDING) | Q(ref_type__in=ACTIVE_INCOME)
    )
    industry = CharacterIndustryJob.objects.filter(**{OWNED_BY: users}, start_date__gte=start, start_date__lt=end)
    hours = defaultdict(set)
    for queryset, field in ((journal, "date"), (industry, "start_date")):
        for *main, hour in distinct(queryset.annotate(hour=TruncHour(field)), *main_key, "hour"):
            hours[tuple(main)].add(hour)
    mains = mains_of(users)
    kills = ZkillKill.objects.filter(character_id__in=mains, killed_at__gte=start, killed_at__lt=end)
    for character_id, hour in distinct(kills.annotate(hour=TruncHour("killed_at")), "character_id", "hour"):
        hours[mains[character_id]].add(hour)
    days = defaultdict(set)
    # the mining ledger has no time of day: days only
    mining = CharacterMiningLedger.objects.filter(**{OWNED_BY: users}, date__gte=start.date(), date__lt=end.date())
    for *main, day in distinct(mining, *main_key, "date"):
        days[tuple(main)].add(day)
    for main, main_hours in hours.items():
        days[main].update(hour.date() for hour in main_hours)
    for main, main_days in days.items():
        yield stat(main, "active_days", len(main_days))
        for day in main_days:
            yield stat(main, "active_day", 1, item_id=day.day)
        main_hours = hours.get(main, ())
        if main_hours:
            yield stat(main, "active_hours", len(main_hours))
        for slot, count in Counter(hour.weekday() * 24 + hour.hour for hour in main_hours).items():
            yield stat(main, "active_slot", count, item_id=slot)


def item_traded(reason):
    """(quantity, item) from corptools' text "<quantity>x <item> @ <price> ISK"; (0, "") when it wrote none."""
    match = re.match(r"(\d+)x (.+) @ ", reason or "")
    return (int(match[1]), match[2]) if match else (0, "")


def market_stats(users, start, end):
    """The largest single sale and purchase per character.

    The journal has no item: corptools writes it into the reason of the
    entries it matched with ESI's transaction list. A sale without one
    counts too, a purchase does not (PURCHASE).
    """
    entries = CharacterWalletJournalEntry.objects.filter(
        character=OuterRef("pk"), date__gte=start, date__lt=end
    )
    # pk settles a tie, so amount and reason come from the same entry
    sale = entries.filter(ref_type="market_transaction", amount__gt=0).order_by("-amount", "pk")
    purchase = entries.filter(PURCHASE).order_by("amount", "pk")
    rows = (
        CharacterAudit.objects.filter(character__character_ownership__user__in=users)
        .annotate(
            sale=Subquery(sale.values("amount")[:1]),
            sale_reason=Subquery(sale.values("reason")[:1]),
            purchase=Subquery(purchase.values("amount")[:1]),
            purchase_reason=Subquery(purchase.values("reason")[:1]),
        )
        .filter(Q(sale__isnull=False) | Q(purchase__isnull=False))
        .values(
            "character__character_ownership__user_id",
            "character__character_id",
            "character__character_name",
            "sale",
            "sale_reason",
            "purchase",
            "purchase_reason",
        )
    )
    trades = []
    for row in rows:
        character = (
            row["character__character_ownership__user_id"],
            row["character__character_id"],
            row["character__character_name"],
        )
        if row["sale"]:
            trades.append((character, "market_biggest_sale", row["sale"], *item_traded(row["sale_reason"])))
        if row["purchase"]:
            trades.append((character, "market_biggest_buy", -row["purchase"], *item_traded(row["purchase_reason"])))
    # the text names the item only, its icon needs the id
    type_ids = dict(
        ItemType.objects.filter(published=True, name__in={item for *_, item in trades}).values_list("name", "pk")
    )
    for character, metric, value, quantity, item in trades:
        shown = f"{dotted(quantity)} × {item}" if quantity > 1 else item
        yield stat(character, metric, value, shown, type_ids.get(item, 0))


def item_prices():
    """{type_id: ISK}: ESI's average price, its adjusted price where it has none; None when ESI fails."""
    try:
        response = requests.get(ESI_PRICES_URL, timeout=(5, 30))
        response.raise_for_status()
        return {row["type_id"]: row.get("average_price") or row.get("adjusted_price") or 0 for row in response.json()}
    except (requests.RequestException, AttributeError, KeyError, TypeError, ValueError) as error:
        logger.warning("eos_wrapped: net worth not updated, no prices: %s", error)
        return None


def net_worth_stats(users, prices):
    """What each character owns now, per item category, and each main's most valuable items.

    Items count at the price of the day: assets, what open sell orders and the
    character's own outstanding contracts hold, and the implants of every
    clone. ISK counts as it is: the wallet and the escrow of buy orders.
    PLEX, blueprint copies and corporation property stay out.
    """
    character = (CHARACTER_ID, CHARACTER_NAME)
    main = (MAIN + "character_id", MAIN + "character_name")
    orders = CharacterMarketOrder.objects.filter(**{OWNED_BY: users}, state="active", is_corporation=False)
    # a contract between two alts is on both: only its issuer counts it
    contracts = Contract.objects.filter(
        **{OWNED_BY: users}, status="outstanding", for_corporation=False, issuer_id=F(CHARACTER_ID)
    )
    held = []
    for queryset, prefix, type_field, quantity in (
        (CharacterAsset.objects.filter(**{OWNED_BY: users}).exclude(blueprint_copy=True), "", "type_id", Sum("quantity")),
        # ESI leaves is_buy_order out on a sell order
        (orders.exclude(is_buy_order=True), "", "type_id", Sum("volume_remain")),
        (
            ContractItem.objects.filter(contract__in=contracts, is_included=True).exclude(raw_quantity=BLUEPRINT_COPY),
            "contract__",
            "type_name_id",
            Sum("quantity"),
        ),
        (Implant.objects.filter(**{"clone__" + OWNED_BY: users}), "clone__", "type_name_id", Count("pk")),
    ):
        fields = [prefix + field for field in (USER_ID, *character, *main)]
        held += queryset.exclude(**{type_field: PLEX_TYPE_ID}).values_list(*fields, type_field).annotate(n=quantity).order_by()
    types = ItemType.objects.filter(pk__in={row[5] for row in held})
    categories = dict(types.values_list("pk", "group__category__name"))
    names = dict(types.values_list("pk", "name"))
    per_character, per_main = defaultdict(int), defaultdict(int)
    for user_id, character_id, character_name, main_id, main_name, type_id, quantity in held:
        if value := quantity * prices.get(type_id, 0):
            per_character[(user_id, character_id, character_name), categories.get(type_id) or ""] += value
            per_main[(user_id, main_id, main_name), type_id] += value
    isk = (
        (CharacterAudit.objects.filter(character__character_ownership__user__in=users), "character__", "balance", "wallet"),
        (orders.filter(is_buy_order=True), CHARACTER, "escrow", "escrow"),
    )
    for queryset, prefix, field, part in isk:
        rows = queryset.values_list(prefix + "character_ownership__user_id", prefix + "character_id", prefix + "character_name")
        for *owner, value in rows.annotate(total=Sum(field)).order_by():
            if value:
                per_character[tuple(owner), part] += value
    for (owner, part), value in per_character.items():
        yield stat(owner, "net_worth", value, part)
    best = defaultdict(list)
    for (main_character, type_id), value in per_main.items():
        best[main_character].append((value, type_id))
    for main_character, values in best.items():
        # the review shows TOP of them; a main's own sum, so nothing beyond it can climb in
        for value, type_id in sorted(values, reverse=True)[:TOP]:
            yield stat(main_character, "net_worth_items", value, names.get(type_id, ""), type_id)


def source_counts(users, start, end, held):
    """How much data a month's build read: rows per source, and the ISK the journal moved."""
    mains = mains_of(users)
    once = {"distinct": True}  # two alts on one killmail are one killmail
    counts = {
        **CharacterWalletJournalEntry.objects.filter(**{OWNED_BY: users}, date__gte=start, date__lt=end).aggregate(
            journal_entries=Count("pk"), journal_isk=Sum(Abs("amount"))
        ),
        **ZkillKill.objects.filter(character_id__in=mains, killed_at__gte=start, killed_at__lt=end).aggregate(
            killmails=Count("killmail_id", **once),
            kills=Count("killmail_id", filter=Q(is_loss=False), **once),
            losses=Count("killmail_id", filter=Q(is_loss=True), **once),
        ),
        "npc_kills": CharacterBountyStat.objects.filter(
            **{"event__entry__" + OWNED_BY: users}, event__entry__date__gte=start, event__entry__date__lt=end
        ).aggregate(n=Sum("qty"))["n"],
        "mining_entries": CharacterMiningLedger.objects.filter(
            **{OWNED_BY: users}, date__gte=start.date(), date__lt=end.date()
        ).count(),
        # as industry_stats() and contract_stats() read them
        "industry_jobs": CharacterIndustryJob.objects.filter(**{OWNED_BY: users}, end_date__gte=start, end_date__lt=end)
        .exclude(status__in=UNFINISHED_JOB_STATUSES)
        .count(),
        "contracts": distinct(
            Contract.objects.filter(**{OWNED_BY: users}, status="finished", date_completed__gte=start, date_completed__lt=end),
            "contract_id",
        ).count(),
        "mains": len({owner[0] for owner in mains.values()}),
        "characters": len(mains),
    }
    if held:
        blueprints = ItemType.objects.filter(group__category=BLUEPRINT_CATEGORY_ID).values("id")
        counts |= CharacterAsset.objects.filter(**{OWNED_BY: users}).aggregate(
            assets=Count("pk"),
            blueprints=Count("pk", filter=Q(type_id__in=blueprints)),
            item_types=Count("type_id", distinct=True),
        )
        counts["market_orders"] = CharacterMarketOrder.objects.filter(
            **{OWNED_BY: users}, state="active", is_corporation=False
        ).count()
        counts["implants"] = Implant.objects.filter(**{"clone__" + OWNED_BY: users}).count()
    # JSON knows no Decimal
    return {key: round(value or 0) for key, value in counts.items()}


def data_basis(months):
    """{source: value} over the sources of a year's built months, oldest first; None where none counted it."""
    basis = {}
    for key in SOURCES_SUMMED + SOURCES_HELD:
        found = [sources[key] for sources in months if key in sources]
        basis[key] = (sum(found) if key in SOURCES_SUMMED else found[-1]) if found else None
    return basis


def stat(character, metric, value, item_name="", item_id=0, killmail_id=0):
    user_id, character_id, character_name = character
    return Stat(
        user_id=user_id,
        character_id=character_id,
        character_name=character_name,
        metric=metric,
        item_id=item_id,
        item_name=item_name,
        value=round(value),
        killmail_id=killmail_id,
    )


def build_month(year, month):
    """Replace the snapshot of one month."""
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + month // 12, month % 12 + 1, 1, tzinfo=timezone.utc)
    users = included_users()
    # kills that arrive while the month is being built may miss it: only those before count as built in
    late_kills = SnapshotMonth.objects.filter(year=year, month=month).values_list("late_kills", flat=True).first() or 0
    stats = [
        row
        for source in (
            journal_stats,
            ansiblex_stats,
            mining_stats,
            industry_stats,
            contract_stats,
            skill_stats,
            npc_stats,
            npc_record_stats,
            pvp_stats,
            activity_stats,
            market_stats,
        )
        for row in source(users, start, end)
    ]
    now = datetime.now(timezone.utc)
    running = (year, month) == (now.year, now.month)
    sources = source_counts(users, start, end, held=running)
    # what is owned now belongs to the running month: a closed month keeps the value
    # of its last build, and so does the running one when ESI has no prices
    prices = item_prices() if running else None
    if prices is not None:
        stats += net_worth_stats(users, prices)
    for row in stats:
        row.year, row.month = year, month
    replaced = Stat.objects.filter(year=year, month=month)
    if prices is None:
        replaced = replaced.exclude(metric__in=NET_WORTH)
    with transaction.atomic():
        replaced.delete()
        Stat.objects.bulk_create(stats, batch_size=1000)
        SnapshotMonth.objects.update_or_create(
            year=year, month=month, defaults={"rows": len(stats), "format": SNAPSHOT_FORMAT, "sources": sources}
        )
        SnapshotMonth.objects.filter(year=year, month=month).update(late_kills=F("late_kills") - late_kills)
    return len(stats)


def year_months(year, today):
    """The months of a year's review, up to the running one."""
    # the December before gives the skill total the year's gain is measured from
    months = [(year - 1, 12)] + [(year, month) for month in range(1, 13)]
    return [month for month in months if month <= (today.year, today.month)]


def update_ore_prices():
    """Store the Jita buy price of every ore mined."""
    type_ids = set(Stat.objects.filter(metric="mining").values_list("item_id", flat=True))
    if not type_ids:
        return
    try:
        response = requests.get(
            PRICES_URL, params={"station": JITA, "types": ",".join(map(str, sorted(type_ids)))}, timeout=(5, 30)
        )
        response.raise_for_status()
        prices = {int(type_id): float(item["buy"]["weightedAverage"]) for type_id, item in response.json().items()}
    except (requests.RequestException, AttributeError, KeyError, TypeError, ValueError) as error:
        logger.warning("eos_wrapped: ore prices not updated: %s", error)
        return
    for type_id in type_ids:
        # 0: no buy order right now, so the last price stays
        if price := prices.get(type_id):
            OrePrice.objects.update_or_create(type_id=type_id, defaults={"price": price})


def build_months(months):
    """Build month after month, yielding (year, month, count); nothing while another build runs."""
    if not cache.add(SNAPSHOT_LOCK_KEY, "lock", SNAPSHOT_LOCK_TIMEOUT):
        logger.info("eos_wrapped: a snapshot build is already running, not started a second time")
        return
    try:
        for year, month in months:
            cache.set(SNAPSHOT_LOCK_KEY, "lock", SNAPSHOT_LOCK_TIMEOUT)
            count = build_month(year, month)
            logger.info("eos_wrapped: %s-%02d rebuilt, %s stats", year, month, count)
            yield year, month, count
        update_ore_prices()
        for year in {year for year, _month in months}:
            cache_ranking(year)
    finally:
        cache.delete(SNAPSHOT_LOCK_KEY)
