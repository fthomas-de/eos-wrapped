from datetime import datetime, timezone

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from eos_wrapped.models import Share, Stat, ZkillKill


# the configuration's change page reads the singleton, which django-solo caches in the dev Redis
@override_settings(SOLO_CACHE=None)
class AdminTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create(username="admin", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.stat = Stat.objects.create(
            user=self.admin,
            year=2026,
            month=5,
            character_id=1,
            character_name="Pilot",
            metric="isk_earned",
            value=1,
        )
        self.share = Share.objects.create(user=self.admin, year=2026)
        self.kill = ZkillKill.objects.create(
            killmail_id=1,
            killmail_hash="abc",
            character_id=1,
            is_loss=False,
            killed_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
            value=1,
        )

    def get(self, name, *args):
        return self.client.get(reverse(f"admin:eos_wrapped_{name}", args=args))

    def test_pages_load(self):
        for name in ("stat", "share", "zkillkill"):
            with self.subTest(name):
                self.assertEqual(self.get(f"{name}_changelist").status_code, 200)
        # date_hierarchy drill-down: date functions on MySQL fail without time zone tables
        self.assertEqual(
            self.client.get(reverse("admin:eos_wrapped_zkillkill_changelist"), {"killed_at__year": 2026}).status_code,
            200,
        )
        self.assertEqual(self.get("wrappedconfiguration_change").status_code, 200)

    def test_task_rows_are_read_only(self):
        for name, obj in (("stat", self.stat), ("zkillkill", self.kill)):
            with self.subTest(name):
                self.assertEqual(self.get(f"{name}_add").status_code, 403)
                self.assertEqual(self.get(f"{name}_delete", obj.pk).status_code, 403)
                self.assertNotContains(self.get(f"{name}_change", obj.pk), 'name="_save"')

    def test_share_can_be_deleted_but_not_added_or_changed(self):
        self.assertEqual(self.get("share_add").status_code, 403)
        self.assertNotContains(self.get("share_change", self.share.pk), 'name="_save"')
        response = self.client.post(reverse("admin:eos_wrapped_share_delete", args=[self.share.pk]), {"post": "yes"})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Share.objects.exists())
