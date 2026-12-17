from datetime import timedelta

import requests
from celery import shared_task

from django.core.cache import cache
from django.utils import timezone

from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.hooks import get_extension_logger

from eos_wrapped.models import ZkillCharacter, ZkillRun
from eos_wrapped.snapshot import build_months, included_users, year_months
from eos_wrapped.zkill import fetch_character

logger = get_extension_logger(__name__)

# one short task at a time, queued one after the other, so zKillboard never
# keeps more than one worker busy, and that only for about a minute
BATCH_SIZE = 30
# one character zKillboard cannot answer must not block every character after it;
# this many in a row means zKillboard itself is in trouble: pause, then go on
# from the first of them
MAX_FAILURES = 3
PAUSE = timedelta(minutes=10)
# about an hour without an answer: leave zKillboard alone until the next run
MAX_PAUSES = 6
# two chains at once would double the load on zKillboard; the lock is held from
# the first batch to the last and renewed per character: long enough for a batch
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
    list(build_months([(previous.year, previous.month), (today.year, today.month)]))


@shared_task
def build_year():
    """Rebuild every month of the running year, closed ones too; only ever started by hand."""
    today = timezone.now().date()
    list(build_months(year_months(today.year, today)))


def missing_characters(run):
    """The characters not fetched since the run started; without a run, all of them."""
    characters = EveCharacter.objects.filter(character_ownership__user__in=included_users())
    if run is None:
        return characters
    fetched = ZkillCharacter.objects.filter(fetched_at__gte=run.started_at)
    return characters.exclude(character_id__in=fetched.values("character_id"))


def try_character(character_id):
    """Fetch one character and record how it went; False when zKillboard failed."""
    # a batch of slow answers, each tried twice, can outlast the lock
    cache.set(LOCK_KEY, "lock", LOCK_TIMEOUT)
    now = timezone.now()
    try:
        fetch_character(character_id)
    except requests.RequestException as error:
        logger.warning("eos_wrapped: zKillboard failed for %s: %s", character_id, error)
        ZkillCharacter.objects.update_or_create(
            character_id=character_id, defaults={"failed_at": now, "error": str(error)[:254]}
        )
        return False
    ZkillCharacter.objects.update_or_create(
        character_id=character_id, defaults={"fetched_at": now, "failed_at": None, "error": ""}
    )
    return True


@shared_task
def fetch_missing():
    """Try the characters the latest run left out once more; after every complete run, and by hand.

    Each one once and without the pauses of fetch_zkill: the characters left
    are the ones that fail, so three in a row say nothing about zKillboard
    and must not keep the others from their turn.
    """
    if not cache.add(LOCK_KEY, "lock", LOCK_TIMEOUT):
        logger.info("eos_wrapped: a zKillboard run is going on, fetch_missing not started")
        return
    try:
        run = ZkillRun.objects.order_by("-pk").first()
        # shortcut: one batch per start, chain it like fetch_zkill if more than that stay missing
        missing = missing_characters(run).order_by("character_id").values_list("character_id", flat=True)[:BATCH_SIZE]
        for character_id in list(missing):
            try_character(character_id)
    finally:
        cache.delete(LOCK_KEY)


@shared_task
def fetch_zkill(after=0, run_id=None):
    """Fetch kills and losses of the next batch of characters, then queue the next batch.

    Started without run_id (by beat or by hand) it opens a new run; the
    batches after it carry the run's id.
    """
    if run_id is None:
        if not cache.add(LOCK_KEY, "lock", LOCK_TIMEOUT):
            logger.info("eos_wrapped: fetch_zkill is already running, not started a second time")
            return
        run = ZkillRun.objects.create()
    else:
        cache.set(LOCK_KEY, "lock", LOCK_TIMEOUT)
        run = ZkillRun.objects.get(pk=run_id)
    character_ids = list(
        EveCharacter.objects.filter(character_ownership__user__in=included_users(), character_id__gt=after)
        .order_by("character_id")
        .values_list("character_id", flat=True)[:BATCH_SIZE]
    )
    failures = 0
    resume_after = after
    for character_id in character_ids:
        if not try_character(character_id):
            failures += 1
            if failures == MAX_FAILURES:
                pause(run, resume_after)
                return
            continue
        failures = 0
        resume_after = character_id
        run.pauses = 0
    run.position = character_ids[-1] if character_ids else after
    run.paused_until = None
    if len(character_ids) == BATCH_SIZE:
        run.save()
        fetch_zkill.delay(character_ids[-1], run.pk)
    else:
        finish(run, ZkillRun.DONE)
        # only now: it takes the lock finish() releases
        fetch_missing.delay()


def pause(run, after):
    """Go on from after once zKillboard has had a rest, or give up for this run."""
    run.pauses += 1
    if run.pauses > MAX_PAUSES:
        logger.warning("eos_wrapped: zKillboard failed again after %s pauses, stopping", MAX_PAUSES)
        finish(run, ZkillRun.STOPPED)
        return
    run.position = after
    run.paused_until = timezone.now() + PAUSE
    run.save()
    logger.warning("eos_wrapped: zKillboard failed %s times in a row, pausing until %s", MAX_FAILURES, run.paused_until)
    fetch_zkill.apply_async((after, run.pk), countdown=PAUSE.total_seconds())


def finish(run, result):
    run.finished_at = timezone.now()
    run.paused_until = None
    run.result = result
    run.save()
    cache.delete(LOCK_KEY)
