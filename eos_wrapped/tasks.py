from datetime import timedelta

from allianceauth.services.hooks import get_extension_logger
from celery import shared_task
from django.utils import timezone

from eos_wrapped.snapshot import build_month

logger = get_extension_logger(__name__)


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
