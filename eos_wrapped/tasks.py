from datetime import timedelta

import requests
from celery import shared_task

from django.core.cache import cache
from django.utils import timezone

from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.hooks import get_extension_logger

from eos_wrapped.snapshot import build_month, included_users
from eos_wrapped.zkill import fetch_character

logger = get_extension_logger(__name__)

# one short task at a time, queued one after the other, so zKillboard never
# keeps more than one worker busy, and that only for about a minute
BATCH_SIZE = 30
# one character zKillboard cannot answer must not block every character after it;
# this many in a row means zKillboard itself is in trouble
MAX_FAILURES = 3
# two chains at once would double the load on zKillboard; the lock is held from
# the first batch to the last and renewed per batch: long enough for a batch
# waiting behind a busy queue, short enough that a chain killed by a worker
# restart does not block the next night
LOCK_KEY = "eos_wrapped-fetch_zkill"
LOCK_TIMEOUT = 60 * 60


@shared_task
def build_snapshot():
    """Rebuild the running and the previous month.

    ESI delivers some data days late; older months stay as they are, so
    corptools' purge of old journal rows cannot change them.
    """
    today = timezone.now().date()
    previous = today.replace(day=1) - timedelta(days=1)
    for day in (previous, today):
        count = build_month(day.year, day.month)
        logger.info("eos_wrapped: %s-%02d rebuilt, %s stats", day.year, day.month, count)


@shared_task
def fetch_zkill(after=0):
    """Fetch kills and losses of the next batch of characters, then queue the next batch."""
    if not after and not cache.add(LOCK_KEY, "lock", LOCK_TIMEOUT):
        logger.info("eos_wrapped: fetch_zkill is already running, not started a second time")
        return
    cache.set(LOCK_KEY, "lock", LOCK_TIMEOUT)
    character_ids = list(
        EveCharacter.objects.filter(character_ownership__user__in=included_users(), character_id__gt=after)
        .order_by("character_id")
        .values_list("character_id", flat=True)[:BATCH_SIZE]
    )
    failures = 0
    for character_id in character_ids:
        try:
            fetch_character(character_id)
            failures = 0
        except requests.RequestException as error:
            failures += 1
            logger.warning("eos_wrapped: zKillboard failed for %s: %s", character_id, error)
            if failures == MAX_FAILURES:
                # leave zKillboard alone until the next run
                logger.warning("eos_wrapped: zKillboard failed %s times in a row, stopping", failures)
                cache.delete(LOCK_KEY)
                return
    if len(character_ids) == BATCH_SIZE:
        fetch_zkill.delay(character_ids[-1])
    else:
        cache.delete(LOCK_KEY)
