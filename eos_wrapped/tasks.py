from datetime import timedelta

import requests
from celery import shared_task

from django.utils import timezone

from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.hooks import get_extension_logger

from eos_wrapped.snapshot import build_month, included_users
from eos_wrapped.zkill import fetch_character

logger = get_extension_logger(__name__)

# one short task at a time, queued one after the other, so zKillboard never
# keeps more than one worker busy, and that only for about a minute
BATCH_SIZE = 30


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
    character_ids = list(
        EveCharacter.objects.filter(character_ownership__user__in=included_users(), character_id__gt=after)
        .order_by("character_id")
        .values_list("character_id", flat=True)[:BATCH_SIZE]
    )
    for character_id in character_ids:
        try:
            fetch_character(character_id)
        except requests.RequestException as error:
            # zKillboard is in trouble: leave it alone until the next run
            logger.warning("eos_wrapped: zKillboard failed for %s, stopping: %s", character_id, error)
            return
    if len(character_ids) == BATCH_SIZE:
        fetch_zkill.delay(character_ids[-1])
