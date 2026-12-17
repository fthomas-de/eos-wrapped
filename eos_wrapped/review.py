"""The yearly review read from the monthly snapshots."""

import random
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import NamedTuple

from eve_sde.models import ItemType

from allianceauth.eveonline.models import EveCharacter
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Max, Q, Sum
from django.utils.dates import MONTHS, MONTHS_3, WEEKDAYS
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from eos_wrapped import __version__
from eos_wrapped.models import OrePrice, PublicRanking, Share, Stat, ZkillKill
from eos_wrapped.templatetags.eos_wrapped import dotted

ISK, M3, SP, COUNT = "ISK", "m³", "SP", ""
TOP = 5
RANKED = 10
# with the version: an update does not empty the cache, and may compute the values differently
RANKING_KEY = f"eos_wrapped-ranking-{__version__}-{{}}"
# longer than a day: the nightly build renews the values before they run out
RANKING_TIMEOUT = 25 * 60 * 60


class Figure(NamedTuple):
    label: str
    metric: str
    unit: str
    # these items of the metric (ref_types) instead of all of them
    item_names: tuple = ()


# what a main owns, stored only when its month is the running one: the review
# takes the latest month that has it, never the sum of the months
NET_WORTH = ("net_worth", "net_worth_items")
# the parts of the net worth that are no item category of the SDE
NET_WORTH_PARTS = {"wallet": _("Wallet"), "escrow": _("Buy orders"), "": _("Other")}

# the journal books research and invention under names of their own
SCIENCE_REF_TYPES = (
    "copying",
    "researching_material_productivity",
    "researching_technology",
    "researching_time_productivity",
    "reverse_engineering",
)


class Card(NamedTuple):
    key: str
    title: str
    figures: tuple
    tops: tuple = ()  # (metric, title)
    # PvP, contracts and activity are stored on the main only: a table per
    # character would show the main and nothing else
    per_character: bool = True
    # Bootstrap colour of its theme, as in THEMES
    colour: str = "secondary"
    # metric its slide shows month by month
    monthly: str = ""


# in the order of THEMES, on the page and in the story
CARDS = (
    Card(
        "pvp",
        _("PvP"),
        (
            Figure(_("Kills"), "pvp_kills", COUNT),
            Figure(_("Solo kills"), "pvp_solo_kills", COUNT),
            Figure(_("Losses"), "pvp_losses", COUNT),
            Figure(_("ISK destroyed"), "pvp_isk_destroyed", ISK),
            Figure(_("ISK lost"), "pvp_isk_lost", ISK),
            Figure(_("Insurance payouts"), "isk_earned", ISK, ("insurance",)),
        ),
        (("pvp_ships", _("Favourite ships")), ("pvp_weapons", _("Favourite weapons"))),
        per_character=False,
        colour="danger",
        monthly="pvp_kills",
    ),
    Card(
        "ratting",
        _("Ratting"),
        (Figure(_("Ratting ISK"), "ratting_isk", ISK), Figure(_("NPCs killed"), "npc_kills", COUNT)),
        (("npc_kills", _("Favourite NPCs")),),
        colour="warning",
    ),
    Card(
        "missions",
        _("Missions and daily goals"),
        (
            Figure(_("Missions"), "missions", COUNT),
            Figure(_("Mission ISK"), "mission_isk", ISK),
            Figure(_("Daily goals"), "daily_goals", COUNT),
            Figure(_("Daily goal ISK"), "daily_goal_isk", ISK),
        ),
        colour="warning",
    ),
    Card(
        "mining",
        _("Mining"),
        (Figure(_("Value at today's prices"), "mining_isk", ISK), Figure(_("Volume"), "mining_m3", M3)),
        (("mining_isk", _("Top ores")),),
        colour="info",
    ),
    Card(
        "manufacturing",
        _("Manufacturing"),
        (
            Figure(_("Most runs of one item"), "manufacturing_products", COUNT),
            Figure(_("Runs"), "manufacturing_runs", COUNT),
            Figure(_("Jobs"), "manufacturing_jobs", COUNT),
            Figure(_("Spent on manufacturing"), "isk_spent", ISK, ("manufacturing",)),
        ),
        (("manufacturing_products", _("Top products (runs)")),),
        colour="primary",
    ),
    Card(
        "reaction",
        _("Reactions"),
        (
            Figure(_("Most runs of one item"), "reaction_products", COUNT),
            Figure(_("Runs"), "reaction_runs", COUNT),
            Figure(_("Jobs"), "reaction_jobs", COUNT),
            Figure(_("Spent on reactions"), "isk_spent", ISK, ("reaction",)),
        ),
        (("reaction_products", _("Top products (runs)")),),
        colour="primary",
    ),
    Card(
        "science",
        _("Research and copying"),
        (
            Figure(_("Most runs of one blueprint"), "science_blueprints", COUNT),
            Figure(_("Runs"), "science_runs", COUNT),
            Figure(_("Jobs"), "science_jobs", COUNT),
            Figure(_("Spent on research and copying"), "isk_spent", ISK, SCIENCE_REF_TYPES),
        ),
        (("science_blueprints", _("Top blueprints (runs)")),),
        colour="primary",
    ),
    Card(
        "trade",
        _("Trade"),
        (
            Figure(_("Sold"), "isk_earned", ISK, ("market_transaction",)),
            Figure(_("Bought"), "market_bought", ISK),
            Figure(_("Sales tax"), "isk_spent", ISK, ("transaction_tax",)),
            Figure(_("Broker fees"), "isk_spent", ISK, ("brokers_fee",)),
        ),
        colour="success",
    ),
    Card(
        "contracts",
        _("Contracts"),
        (Figure(_("Contracts"), "contracts", COUNT), Figure(_("Contract ISK"), "contract_isk", ISK)),
        (("contracts", _("By type")),),
        per_character=False,
        colour="success",
    ),
    Card("isk_earned", _("ISK earned"), (Figure(_("ISK earned"), "isk_earned", ISK),), (("isk_earned", _("Top sources")),), monthly="isk_earned"),
    Card("isk_spent", _("ISK spent"), (Figure(_("ISK spent"), "isk_spent", ISK),), (("isk_spent", _("Top expenses")),)),
    Card(
        "net_worth",
        _("Net worth"),
        (Figure(_("Net worth"), "net_worth", ISK),),
        (("net_worth", _("By category")), ("net_worth_items", _("Most valuable items"))),
    ),
    Card("skills", _("Skills"), (Figure(_("Skill points gained"), "skill_gain", SP),)),
    Card(
        "activity",
        _("Activity"),
        (Figure(_("Active days"), "active_days", COUNT), Figure(_("Active hours"), "active_hours", COUNT)),
        per_character=False,
        monthly="active_hours",
    ),
    Card(
        "ansiblex",
        _("Ansiblex"),
        (Figure(_("Jumps"), "ansiblex_jumps", COUNT), Figure(_("Fees"), "isk_spent", ISK, ("structure_gate_jump",))),
        (("ansiblex_routes", _("Favourite routes")),),
    ),
)

# (label, metric): the largest single value of the year, not the sum of its months
BIGGEST = (
    (_("Biggest kill"), "pvp_biggest_kill"),
    (_("Biggest loss"), "pvp_biggest_loss"),
    (_("Biggest purchase"), "market_biggest_buy"),
    (_("Biggest sale"), "market_biggest_sale"),
)
# (label, metric, unit): the ship type lost most often in the year, its months added up
MOST_LOST = (_("Most ships lost of one type"), "pvp_lost_ships", COUNT)
# (label, metric, unit): the largest single value again, with its day; None reads "NPC"/"NPCs"
BEST_DAYS = (
    (_("Most NPCs in a day"), "npc_best_day", None),
    (_("Most NPCs in one tick"), "npc_biggest_tick_kills", None),
    (_("Biggest bounty tick"), "npc_biggest_tick_isk", ISK),
)
DAY_METRICS = {metric for _, metric, _unit in BEST_DAYS}
# the value of one character (the best of a player's); everything else adds all of them up
SINGLE_CHARACTER = {*(metric for _, metric in BIGGEST), "npc_biggest_tick_kills", "npc_biggest_tick_isk", "skill_gain"}
# the item with the most runs in the year, main and alts together; everything else adds all items up
ONE_ITEM = {"manufacturing_products", "reaction_products", "science_blueprints"}
# read by year_records() only: no card shows their sum
RECORDS = ("active_day", *(metric for _, metric in BIGGEST), MOST_LOST[1], *DAY_METRICS)

RANKED_RECORDS = (
    *((label, metric, ISK) for label, metric in BIGGEST),
    MOST_LOST,
    *BEST_DAYS,
)

# {key: figure}: the sums of the year
RANKINGS = {
    "isk_earned": Figure(_("ISK earned"), "isk_earned", ISK),
    "net_worth": Figure(_("Net worth"), "net_worth", ISK),
    "insurance": Figure(_("Insurance payouts"), "isk_earned", ISK, ("insurance",)),
    "ratting_isk": Figure(_("Ratting ISK"), "ratting_isk", ISK),
    "mining_isk": Figure(_("Mining value"), "mining_isk", ISK),
    "mining_m3": Figure(_("Mined volume"), "mining_m3", M3),
    "skill_gain": Figure(_("Skill points gained"), "skill_gain", SP),
    "pvp_kills": Figure(_("PvP kills"), "pvp_kills", COUNT),
    "pvp_solo_kills": Figure(_("Solo kills"), "pvp_solo_kills", COUNT),
    "pvp_isk_destroyed": Figure(_("ISK destroyed"), "pvp_isk_destroyed", ISK),
    "manufacturing_runs": Figure(_("Most manufacturing runs of one item"), "manufacturing_products", COUNT),
    "reaction_runs": Figure(_("Most reaction runs of one item"), "reaction_products", COUNT),
    "science_runs": Figure(_("Most research and copying runs of one blueprint"), "science_blueprints", COUNT),
    "manufacturing": Figure(_("Spent on manufacturing"), "isk_spent", ISK, ("manufacturing",)),
    "reaction": Figure(_("Spent on reactions"), "isk_spent", ISK, ("reaction",)),
    "science": Figure(_("Spent on research and copying"), "isk_spent", ISK, SCIENCE_REF_TYPES),
    "trade_sold": Figure(_("Sold"), "isk_earned", ISK, ("market_transaction",)),
    "trade_bought": Figure(_("Bought"), "market_bought", ISK),
    "missions": Figure(_("Missions"), "missions", COUNT),
    "daily_goals": Figure(_("Daily goals"), "daily_goals", COUNT),
    "ansiblex_jumps": Figure(_("Ansiblex jumps"), "ansiblex_jumps", COUNT),
    "active_hours": Figure(_("Active hours"), "active_hours", COUNT),
}

# {key: unit} of every ranking category except the streak; None reads "NPC"/"NPCs"
UNITS = {
    **{metric: unit for _label, metric, unit in RANKED_RECORDS},
    **{key: figure.unit for key, figure in RANKINGS.items()},
}

# {key: label} of every ranking category: the keys of PublicRanking
LABELS = {
    "active_day": _("Longest streak"),
    **{metric: label for label, metric, _unit in RANKED_RECORDS},
    **{key: figure.label for key, figure in RANKINGS.items()},
}

# (title, Bootstrap colour, keys): every ranking category once, in the order of the page
THEMES = (
    (
        _("PvP"),
        "danger",
        (
            "pvp_biggest_kill",
            "pvp_kills",
            "pvp_solo_kills",
            "pvp_isk_destroyed",
            "pvp_biggest_loss",
            "pvp_lost_ships",
            "insurance",
        ),
    ),
    (
        _("PvE"),
        "warning",
        ("ratting_isk", "npc_best_day", "npc_biggest_tick_kills", "npc_biggest_tick_isk", "missions", "daily_goals"),
    ),
    (_("Mining"), "info", ("mining_isk", "mining_m3")),
    (
        _("Industry"),
        "primary",
        ("manufacturing_runs", "reaction_runs", "science_runs", "manufacturing", "reaction", "science"),
    ),
    (_("Trade"), "success", ("trade_sold", "trade_bought", "market_biggest_sale", "market_biggest_buy")),
    (_("General"), "secondary", ("isk_earned", "net_worth", "skill_gain", "active_hours", "active_day", "ansiblex_jumps")),
)

# {key: pilot title} for the category a player ranks best in: titles of the game itself
# (SDE, characterTitles.jsonl), whose official translations belong into the catalogues
TITLES = {
    "pvp_biggest_kill": _("Opportunist"),
    "pvp_kills": _("Wardog"),
    "pvp_solo_kills": _("Duelist"),
    "pvp_isk_destroyed": _("Steel Shatterer"),
    "pvp_biggest_loss": _("Meat Popsicle"),
    "pvp_lost_ships": _("Unbreakable Warrior"),
    "insurance": _("Recycling Enthusiast"),
    "ratting_isk": _("Enforcer"),
    "npc_best_day": _("Rat Eradicator"),
    "npc_biggest_tick_kills": _("Rat Catcher"),
    "npc_biggest_tick_isk": _("System Sweeper"),
    "missions": _("Epic Hero"),
    "daily_goals": _("Insightful Operator"),
    "mining_isk": _("Rockhound"),
    "mining_m3": _("Moissanite Tunneler"),
    "manufacturing_runs": _("Industrialist"),
    "reaction_runs": _("Cloudwright"),
    "science_runs": _("Research Assistant"),
    "manufacturing": _("Titan of Industry"),
    "reaction": _("Metallurgist"),
    "science": _("Head of Intelligence"),
    "trade_sold": _("Market Tycoon"),
    "trade_bought": _("Big Spender"),
    "market_biggest_sale": _("Elite Trader"),
    "market_biggest_buy": _("Premium Trader"),
    "isk_earned": _("Executive Pilot"),
    "net_worth": _("Magnate"),
    "skill_gain": _("Graduate"),
    "active_hours": _("Explorer"),
    "active_day": _("Trailmaster"),
    "ansiblex_jumps": _("Corridor Architect"),
}

# Font Awesome symbol in a card's title, by card key (review) or ref_type or metric (ranking)
ICONS = {
    "isk_earned": "coins",
    "insurance": "shield-halved",
    "isk_spent": "wallet",
    "net_worth": "sack-dollar",
    "ratting": "crosshairs",
    "ratting_isk": "crosshairs",
    "npc_best_day": "crosshairs",
    "npc_biggest_tick_kills": "crosshairs",
    "npc_biggest_tick_isk": "crosshairs",
    "missions": "clipboard-list",
    "daily_goals": "calendar-check",
    "mining": "person-digging",
    "mining_isk": "person-digging",
    "mining_m3": "cubes",
    "skills": "graduation-cap",
    "skill_gain": "graduation-cap",
    "manufacturing_runs": "industry",
    "reaction_runs": "flask-vial",
    "science": "microscope",
    "science_runs": "scroll",
    "manufacturing": "hammer",
    "reaction": "flask",
    "trade": "scale-balanced",
    "trade_sold": "hand-holding-dollar",
    "trade_bought": "cart-shopping",
    "market_biggest_sale": "hand-holding-dollar",
    "market_biggest_buy": "cart-shopping",
    "ansiblex": "route",
    "ansiblex_jumps": "route",
    "contracts": "file-contract",
    "pvp": "skull",
    "pvp_kills": "skull",
    "pvp_solo_kills": "user-ninja",
    "pvp_biggest_kill": "skull",
    "pvp_biggest_loss": "explosion",
    "pvp_lost_ships": "rocket",
    "pvp_isk_destroyed": "explosion",
    "activity": "clock",
    "active_hours": "clock",
    "active_day": "fire",
}


def year_sums(stats, year, by):
    """{key: {metric: Counter({(item_id, item_name): value})}} over the months of one year.

    `stats` may hold other years: the skill gain needs the last total before
    the year. Also returns the ores without a price, and per
    (key, character_id) the month a skill gain starts at when there is no
    total before the year.
    """
    sums = defaultdict(lambda: defaultdict(Counter))
    latest = stats.filter(year=year, metric__in=NET_WORTH).aggregate(month=Max("month"))["month"]
    rows = (
        stats.filter(year=year)
        .exclude(metric__in=RECORDS)
        .exclude(Q(metric__in=NET_WORTH) & ~Q(month=latest))
        .values(by, "metric", "item_id", "item_name")
        .annotate(total=Sum("value"))
        .order_by()
    )
    for row in rows:
        sums[row[by]][row["metric"]][row["item_id"], row["item_name"]] += row["total"]
    return sums, add_mining(sums), add_skill_gain(sums, stats, year, by)


def add_mining(sums):
    """Values the mined quantities at today's price and in m³."""
    ids = {item_id for metrics in sums.values() for item_id, _ in metrics["mining"]}
    prices = dict(OrePrice.objects.filter(type_id__in=ids).values_list("type_id", "price"))
    volumes = dict(ItemType.objects.filter(pk__in=ids).values_list("pk", "volume"))
    unpriced = set()
    for metrics in sums.values():
        for (item_id, name), quantity in metrics["mining"].items():
            if item_id not in prices:
                unpriced.add(name)
            metrics["mining_isk"][item_id, name] = round(quantity * float(prices.get(item_id, 0)))
            metrics["mining_m3"][item_id, name] = round(quantity * (volumes.get(item_id) or 0))
    return unpriced


def add_skill_gain(sums, stats, year, by):
    """Last total of the year minus the last total before it, per character."""
    rows = (
        stats.filter(metric="skill_points", year__lte=year)
        .values_list(by, "character_id", "year", "month", "value")
        .order_by("year", "month")
    )
    before, first, last = {}, {}, {}
    for key, character_id, row_year, month, value in rows:
        character = key, character_id
        if row_year < year:
            before[character] = value
        else:
            first.setdefault(character, (value, date(row_year, month, 1)))
            last[character] = value
    since = {}
    for character, value in last.items():
        start = before.get(character)
        if start is None:
            start, since[character] = first[character]
        # one item per character: figure_value() takes the best of them
        sums[character[0]]["skill_gain"][character[1], ""] = value - start
    return since


def figure_value(metrics, figure):
    values = [value for (_, name), value in metrics[figure.metric].items() if not figure.item_names or name in figure.item_names]
    return max(values, default=0) if figure.metric in SINGLE_CHARACTER | ONE_ITEM else sum(values)


def top(items, count):
    return sorted(((item_id, name, value) for (item_id, name), value in items.items() if value), key=lambda row: -row[2])[:count]


def favourite_time(slots):
    """The weekday and hour (EVE time) with the most active hours."""
    if not slots:
        return None
    slot, _ = max(slots, key=slots.get)
    return {"weekday": WEEKDAYS[slot // 24], "hour": slot % 24, "until": slot % 24 + 1}


def longest_streak(days):
    best = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous == day - timedelta(days=1) else 1
        best = max(best, run)
        previous = day
    return best


def year_records(stats, year):
    """{user_id: (active days, {month: active hours}, {metric: (killmail_id, type_id, detail, value)})} of one year."""
    records = defaultdict(lambda: (set(), Counter(), {}))
    lost = Counter()
    # by day, so a tie keeps the earlier one
    rows = (
        stats.filter(year=year, metric__in=(*RECORDS, "active_hours"))
        .values_list("user", "metric", "month", "item_id", "item_name", "value", "killmail_id")
        .order_by("month", "item_id")
    )
    for user_id, metric, month, item_id, item_name, value, killmail_id in rows:
        days, hours, best = records[user_id]
        if metric == MOST_LOST[1]:
            # the running total competes: it only grows, so the largest one wins in the end
            lost[user_id, item_id] += value
            value = lost[user_id, item_id]
        if metric == "active_day":
            days.add(date(year, month, item_id))
        elif metric == "active_hours":
            hours[month] += value
        elif value > best.get(metric, (0,))[-1]:
            # item_id is the day of the month there, not a type
            shown = (0, date(year, month, item_id)) if metric in DAY_METRICS else (item_id, item_name)
            best[metric] = (killmail_id, *shown, value)
    return records


def highlights(days, hours, best):
    """(label, type_id, detail, value, unit, killmail_id, metric) for each record of the year the main has."""
    records = []
    if days:
        streak = longest_streak(days)
        records.append((_("Longest streak"), 0, "", streak, ngettext("day", "days", streak), 0, "active_day"))
    if hours:
        # a tie goes to the earlier month, not to whichever row came first
        month = max(sorted(hours), key=hours.get)
        unit = ngettext("hour", "hours", hours[month])
        records.append((_("Most active month"), 0, MONTHS[month], hours[month], unit, 0, "active_hours"))
    for label, metric in BIGGEST:
        if metric in best:
            killmail_id, *shown = best[metric]
            records.append((label, *shown, ISK, killmail_id, metric))
    label, metric, unit = MOST_LOST
    if metric in best:
        killmail_id, *shown = best[metric]
        records.append((label, *shown, unit, killmail_id, metric))
    for label, metric, unit in BEST_DAYS:
        if metric in best:
            killmail_id, type_id, day, value = best[metric]
            unit = ngettext("NPC", "NPCs", value) if unit is None else unit
            records.append((label, type_id, day, value, unit, killmail_id, metric))
    order = [key for _title, _colour, keys in THEMES for key in keys]
    return sorted(records, key=lambda record: order.index(record[-1]))


def month_bars(stats, year):
    """{metric: [(month, value, percent of the best month)]} of the cards that show their months."""
    sums = defaultdict(Counter)
    rows = (
        stats.filter(year=year, metric__in=[card.monthly for card in CARDS if card.monthly])
        .values_list("metric", "month")
        .annotate(total=Sum("value"))
        .order_by()
    )
    for metric, month, total in rows:
        sums[metric][month] = total
    return {
        metric: [(MONTHS_3[month], months[month], months[month] * 100 // best) for month in MONTHS_3]
        for metric, months in sums.items()
        if (best := max(months.values())) > 0
    }


def ship_quiz(flown):
    """The favourite ship among two others of its class and tech level; None without two."""
    best = top(flown, 1)
    ship = best and ItemType.objects.filter(pk=best[0][0], group__isnull=False).first()
    if not ship:
        return None
    _id, name, kills = best[0]
    # a ship flown just as often would be a right answer too
    tied = [type_id for (type_id, _name), value in flown.items() if value == kills]
    others = list(
        ItemType.objects.filter(group=ship.group, meta_group_id_raw=ship.meta_group_id_raw, published=True)
        .exclude(pk__in=tied)
        .values_list("pk", "name")
    )
    if len(others) < 2:
        return None
    choices = [(ship.pk, name), *random.sample(others, 2)]
    random.shuffle(choices)
    return {"ship_id": ship.pk, "name": name, "kills": kills, "choices": choices}


def page(user, year, own):
    """Everything the review page of one main shows; per character only on its own page."""
    stats = Stat.objects.filter(user=user)
    by_character, unpriced, since = year_sums(stats, year, "character_id")
    # the latest name wins: a character may have been renamed during the year
    names = dict(stats.filter(year=year).order_by("month").values_list("character_id", "character_name"))
    total = defaultdict(Counter)
    for metrics in by_character.values():
        for metric, items in metrics.items():
            total[metric].update(items)
    places = own_places(user.pk, year) if by_character else {}
    bars = month_bars(stats, year)
    ranking_keys = {(figure.metric, figure.item_names): key for key, figure in RANKINGS.items()}
    cards = []
    for card in CARDS:
        entry = {
            "card": card,
            "icon": ICONS[card.key],
            # of the first figure, the large one of the slide
            "place": places.get(ranking_keys.get((card.figures[0].metric, card.figures[0].item_names))),
            "months": bars.get(card.monthly),
            "figures": [(figure.label, figure_value(total, figure), figure.unit, figure.metric) for figure in card.figures],
            "tops": [(metric, title, top(total[metric], TOP)) for metric, title in card.tops],
        }
        if card.key == "net_worth":
            parts = entry["tops"][0][2]
            parts[:] = [(item_id, NET_WORTH_PARTS.get(name, name), value) for item_id, name, value in parts]
        if card.key == "ansiblex" and (routes := entry["tops"][0][2]):
            # most gates have no known name: without the rest the list would look complete
            other = sum(total["ansiblex_jumps"].values()) - sum(jumps for _id, _name, jumps in routes)
            if other > 0:
                routes.append((0, _("Other Ansiblexes"), other))
        # every top list is a breakdown of one of the card's figures
        entry["empty"] = not any(value for _, value, *_rest in entry["figures"])
        if own and card.per_character:
            entry["characters"] = [
                (names[character_id], values)
                for character_id, metrics in sorted(by_character.items(), key=lambda item: names[item[0]])
                if any(values := [figure_value(metrics, figure) for figure in card.figures])
            ]
        cards.append(entry)
    gains = total["skill_gain"]
    best_skilled = max(gains, key=gains.get)[0] if gains else None
    # a tie keeps the order of THEMES
    best = sorted(places.items(), key=lambda item: item[1][0])[:TOP]
    return {
        "has_data": bool(by_character),
        "cards": cards,
        "favourite_time": favourite_time(total["active_slot"]),
        "highlights": highlights(*year_records(stats, year)[user.pk]),
        "single_character": SINGLE_CHARACTER,
        "quiz": ship_quiz(total["pvp_ships"]),
        "pilot_title": TITLES[best[0][0]] if best else None,
        "best_places": [
            (LABELS[key], ICONS[key], value, unit_of(key, value), place, count)
            for key, (place, count, value) in best
        ],
        "skills_since": since.get((best_skilled, best_skilled)),
        "unpriced": sorted(unpriced),
    }


def players_on(killmail_ids):
    """{killmail_id: {user_id}} of our players on the killers' side; alts count as their player."""
    on_killmail = ZkillKill.objects.filter(killmail_id__in=killmail_ids, is_loss=False).values_list(
        "killmail_id", "character_id"
    )
    owners = dict(
        EveCharacter.objects.filter(
            character_id__in={character_id for _, character_id in on_killmail}, character_ownership__isnull=False
        ).values_list("character_id", "character_ownership__user")
    )
    players = defaultdict(set)
    for killmail_id, character_id in on_killmail:
        if character_id in owners:
            players[killmail_id].add(owners[character_id])
    return dict(players)


def ranked_values(year):
    """({key: [(value, user_id, type_id, detail, killmail_id)]}, {killmail_id: {user_id}}) of every player.

    Cached for everyone: nothing in it may depend on the viewer, their
    language or who has shared.
    """
    # only what the cards need, as this covers every player; add_mining() and add_skill_gain() derive theirs
    needed = {
        "mining",
        "skill_points",
        *(figure.metric for figure in RANKINGS.values()),
    }
    by_user, _unpriced, _since = year_sums(Stat.objects.filter(metric__in=needed), year, "user")
    records = year_records(Stat.objects.all(), year)
    values = {
        "active_day": [(longest_streak(days), user_id, 0, "", 0) for user_id, (days, _hours, _best) in records.items() if days]
    }
    for _label, metric, _unit in RANKED_RECORDS:
        values[metric] = [
            (value, user_id, type_id, detail, killmail_id)
            for user_id, (_days, _hours, best) in records.items()
            if metric in best
            for killmail_id, type_id, detail, value in [best[metric]]
        ]
    for key, figure in RANKINGS.items():
        values[key] = [
            (value, user_id, 0, "", 0) for user_id, metrics in by_user.items() if (value := figure_value(metrics, figure))
        ]
    # the fees as the detail of the jumps
    fees = Figure("", "isk_spent", ISK, ("structure_gate_jump",))
    values["ansiblex_jumps"] = [
        (jumps, user_id, 0, figure_value(by_user[user_id], fees), 0)
        for jumps, user_id, *_rest in values["ansiblex_jumps"]
    ]
    for key, figure in RANKINGS.items():
        if figure.metric in ONE_ITEM:
            values[key] = [
                (runs, user_id, type_id, name, 0)
                for _runs, user_id, *_rest in values[key]
                for type_id, name, runs in top(by_user[user_id][figure.metric], 1)
            ]
    return values, players_on({row[-1] for row in values["pvp_biggest_kill"]})


def cache_ranking(year):
    """Renew the values behind the ranking, so that no visitor waits for them after a build."""
    cache.set(RANKING_KEY.format(year), ranked_values(year), RANKING_TIMEOUT)


def one_row_per_kill(held, shared, on_killmail):
    """(the rows of `held` with each kill once, {its player: the other players on the killmail}).

    The row goes to someone who shared, if any of those whose biggest kill it is did.
    """
    kills = defaultdict(list)
    for row in held:
        # without a killmail the player stands alone; negative, so it cannot meet a killmail's id
        kills[row[-1] or -row[1]].append(row)
    rows, others = [], {}
    for killmail_id, same in kills.items():
        row = max(same, key=lambda row: (row[1] in shared, row[1]))
        rows.append(row)
        # on_killmail: also those with a bigger kill of their own
        others[row[1]] = ({other[1] for other in same} | on_killmail.get(killmail_id, set())) - {row[1]}
    return rows, others


def cached_values(year):
    """ranked_values() of the players in the alliance now: whoever left since the build is out at once."""
    # snapshot.py imports this module
    from eos_wrapped.snapshot import alliance_users

    values, on_killmail = cache.get_or_set(RANKING_KEY.format(year), lambda: ranked_values(year), RANKING_TIMEOUT)
    # not included_users(): who lost their main since the build stays, by username
    included = set(alliance_users().values_list("pk", flat=True))
    return (
        {key: [row for row in rows if row[1] in included] for key, rows in values.items()},
        {killmail_id: players & included for killmail_id, players in on_killmail.items()},
    )


def placed(key, values, on_killmail, shared):
    """([(place, row)] of one category, best first, {player: the others on their kill})."""
    held, others = values[key], {}
    if key == "pvp_biggest_kill":
        held, others = one_row_per_kill(held, shared, on_killmail)
    return list(enumerate(sorted(held, key=lambda row: row[:2], reverse=True), 1)), others


def own_row(places, others, user_id):
    # the first one: a kill among the best under someone else's name is the player's too
    return next((row for row in places if user_id in {row[1][1], *others.get(row[1][1], ())}), None)


def own_places(user_id, year):
    """{key: (place, number of places, value)} of one player, as the ranking page counts them, in the order of THEMES."""
    values, on_killmail = cached_values(year)
    shared = set(Share.objects.filter(year=year).values_list("user", flat=True))
    own = {}
    for _title, _colour, keys in THEMES:
        for key in keys:
            places, others = placed(key, values, on_killmail, shared)
            if row := own_row(places, others, user_id):
                own[key] = row[0], len(places), row[1][0]
    return own


def unit_of(key, value):
    if key == "active_day":
        return ngettext("day", "days", value)
    return ngettext("NPC", "NPCs", value) if UNITS[key] is None else UNITS[key]


def ranking(year, viewer_id):
    """[(title, colour, [(label, icon, rows, public, single character)])], the best mains per category of each theme.

    Everyone in the alliance is ranked; whoever has not shared carries neither user,
    character nor name. A public category names everyone, but whoever has
    not shared carries no user: their review stays closed. A row starts with
    its place; a viewer further down than RANKED gets their own row after the
    others. The last three fields of a row are whether it is the viewer's own,
    (number, names, whether the viewer is one of them) of the other players on
    the same kill, and its killmail, 0 unless one of these players is named:
    zKillboard names everyone on it.
    """
    values, on_killmail = cached_values(year)
    public = set(PublicRanking.objects.values_list("key", flat=True))
    shared = set(Share.objects.filter(year=year).values_list("user", flat=True))
    users = User.objects.all() if public else User.objects.filter(pk__in=shared)
    everyone = {
        # without a main the username, as on the review page
        pk: (pk if pk in shared else None, character_id, name or username)
        for pk, username, character_id, name in users.values_list(
            "pk", "username", "profile__main_character__character_id", "profile__main_character__character_name"
        )
    }
    sharing = {pk: main for pk, main in everyone.items() if pk in shared}

    def named(user_ids, mains):
        """(number, "name, name, 3 × Anonymous", viewer among them), None without any."""
        if not user_ids:
            return None
        names = sorted(mains[user_id][2] for user_id in user_ids if user_id in mains)
        if hidden := len(user_ids) - len(names):
            names.append(f"{hidden} × {_('Anonymous')}")
        return len(user_ids), ", ".join(names), viewer_id in user_ids

    def best_of(key):
        """The rows of one card."""
        with_fees = key == "ansiblex_jumps"
        places, others = placed(key, values, on_killmail, shared)
        mains = everyone if key in public else sharing
        own = own_row(places, others, viewer_id)
        best = places[:RANKED]
        if own and own[0] > RANKED:
            best.append(own)
        return [
            (
                place,
                *mains.get(user_id, (None, None, None)),
                type_id,
                "" if with_fees else detail,
                value,
                f"({dotted(detail)} {ISK})" if with_fees and detail else unit_of(key, value),
                user_id == viewer_id,
                named(others.get(user_id), mains),
                killmail_id if mains.keys() & {user_id, *others.get(user_id, ())} else 0,
            )
            for place, (value, user_id, type_id, detail, killmail_id) in best
        ]

    return [
        (title, colour, [(LABELS[key], ICONS[key], best_of(key), key in public, key in SINGLE_CHARACTER) for key in keys])
        for title, colour, keys in THEMES
    ]
