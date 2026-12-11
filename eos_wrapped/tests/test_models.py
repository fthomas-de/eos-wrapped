from datetime import datetime, timezone

from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.test import TestCase

from eos_wrapped.models import Share, ZkillKill


class ShareTest(TestCase):
    def test_one_share_per_user_and_year(self):
        user = User.objects.create(username="pilot")
        Share.objects.create(user=user, year=2026)
        Share.objects.create(user=user, year=2027)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Share.objects.create(user=user, year=2026)


class ZkillKillTest(TestCase):
    def kill(self, character_id):
        return ZkillKill.objects.create(
            killmail_id=1,
            killmail_hash="abc",
            character_id=character_id,
            is_loss=False,
            killed_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
            value=1_000_000,
        )

    def test_one_row_per_killmail_and_character(self):
        # two alts on the same killmail each get a row; build_month counts it once per main
        self.kill(10)
        self.kill(11)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.kill(10)
