from collections import Counter
from datetime import datetime, timedelta, timezone
from time import sleep

import requests
from django.db.models import F, Max
from django.utils.dateparse import parse_datetime

from eos_wrapped import __version__
from eos_wrapped.models import SnapshotMonth, ZkillKill

URL = "https://zkillboard.com/api/characterID/{}/page/{}/"
# zKillboard asks for a User-Agent naming the project; requests sends gzip by itself
HEADERS = {"User-Agent": f"eos-wrapped/{__version__} (+https://github.com/fthomas-de/eos-wrapped)"}
# zKillboard can take over 30 seconds for a character it has not looked up for a while
TIMEOUT = (5, 60)
PAUSE = 1
RETRY_PAUSE = 10
NO_ANSWER = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)
PAGE_SIZE = 200
MAX_PAGES = 100
# the first year with a review
FIRST_DAY = datetime(2026, 1, 1, tzinfo=timezone.utc)
# killmails reach zKillboard days after the fight, so look back past the newest one we have
LATE = timedelta(days=7)


def get_page(character_id, page):
    for last_try in (False, True):
        try:
            response = requests.get(URL.format(character_id, page), headers=HEADERS, timeout=TIMEOUT)
        except NO_ANSWER:
            # mostly gone a moment later: without a second try the character is missing until the next run
            if last_try:
                raise
            sleep(RETRY_PAUSE)
            continue
        # about one request a second: zKillboard asks to avoid bursts
        sleep(PAUSE)
        if response.status_code != 429:
            break
        retry_after = response.headers.get("Retry-After", "")
        sleep(int(retry_after) if retry_after.isdigit() else RETRY_PAUSE)
    response.raise_for_status()
    return response.json()


def to_row(character_id, killmail):
    victim = killmail["victim"]
    is_loss = victim.get("character_id") == character_id
    me = victim if is_loss else next((a for a in killmail["attackers"] if a.get("character_id") == character_id), {})
    return ZkillKill(
        killmail_id=killmail["killmail_id"],
        killmail_hash=killmail["zkb"]["hash"],
        character_id=character_id,
        is_loss=is_loss,
        killed_at=parse_datetime(killmail["killmail_time"]),
        value=round(killmail["zkb"]["totalValue"]),
        ship_type_id=me.get("ship_type_id"),
        weapon_type_id=None if is_loss else me.get("weapon_type_id"),
        victim_ship_type_id=victim.get("ship_type_id"),
        solo=bool(killmail["zkb"].get("solo")),
        # never null: that would fetch the killmail again every night
        victim_character_id=victim.get("character_id", 0),
        victim_corporation_id=victim.get("corporation_id", 0),
        victim_alliance_id=victim.get("alliance_id", 0),
    )


def fetch_character(character_id):
    """Store the character's new kills and losses; newest first, so stop at what we have."""
    # rows from before the victim was stored (its ship and solo are older) do not
    # count as had: the next fetch takes them again and fills in all of them
    complete = ZkillKill.objects.filter(character_id=character_id, victim_corporation_id__isnull=False)
    newest = complete.aggregate(Max("killed_at"))["killed_at__max"]
    since = max(FIRST_DAY, newest - LATE) if newest else FIRST_DAY
    rows = []
    for page in range(1, MAX_PAGES + 1):
        rows += [to_row(character_id, killmail) for killmail in get_page(character_id, page)]
        if len(rows) < page * PAGE_SIZE or rows[-1].killed_at < since:
            break
    # all pages first: a failed page stores nothing, so the next run starts from the same point
    rows = [row for row in rows if row.killed_at >= since]
    had = set(complete.filter(killed_at__gte=since).values_list("killmail_id", flat=True))
    ZkillKill.objects.bulk_create(
        rows,
        batch_size=1000,
        update_conflicts=True,
        update_fields=[
            "victim_ship_type_id",
            "solo",
            "victim_character_id",
            "victim_corporation_id",
            "victim_alliance_id",
        ],
    )
    # for the Status page: months already built miss these until they are built again
    late = Counter((row.killed_at.year, row.killed_at.month) for row in rows if row.killmail_id not in had)
    for (year, month), count in late.items():
        SnapshotMonth.objects.filter(year=year, month=month).update(late_kills=F("late_kills") + count)
