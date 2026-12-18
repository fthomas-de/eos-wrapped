from django.conf import settings
from django.db import models

from allianceauth.eveonline.models import EveAllianceInfo

from solo.models import SingletonModel


class General(models.Model):
    """Meta model for app permissions"""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = (
            ("basic_access", "Can view their own yearly review"),
            ("view_status", "Can view the zKillboard and snapshot status"),
        )


class WrappedConfiguration(SingletonModel):
    alliance = models.ForeignKey(
        EveAllianceInfo,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text="A main is included when one of its characters is in this alliance now.",
    )

    def __str__(self):
        return "Configuration"


class Stat(models.Model):
    """One aggregated value of one character in one month.

    A closed month is never recomputed, so corptools' purge of old journal
    rows cannot change a review afterwards.
    """

    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    # the main at snapshot time: a character that changes owner later keeps
    # counting for the player who flew it that month
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    character_id = models.PositiveIntegerField()
    character_name = models.CharField(max_length=254)
    metric = models.CharField(max_length=32)
    # 0 and "" when a metric has no item, or the item is a name only (ref_type)
    item_id = models.PositiveIntegerField(default=0)
    item_name = models.CharField(max_length=254, blank=True, default="")
    value = models.BigIntegerField()
    # only on the biggest kill and loss: they link to zKillboard, and the ranking
    # shows one killmail once, however many players were on it. 0 also when the
    # month was built before it was stored
    killmail_id = models.PositiveIntegerField(default=0)

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["year", "month"]),
            models.Index(fields=["user", "year", "metric"]),
            models.Index(fields=["year", "metric"]),
        ]


# add one whenever build_month() stores something else than before: the Status page
# then asks for a rebuild. Not for changes to the pages alone
SNAPSHOT_FORMAT = 8


class SnapshotMonth(models.Model):
    """When a month was last built, for the status page."""

    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    built_at = models.DateTimeField(auto_now=True)
    rows = models.PositiveIntegerField()
    # SNAPSHOT_FORMAT at the build
    format = models.PositiveSmallIntegerField(default=0)
    # killmails of the month stored or completed since the build, one per character on them
    late_kills = models.PositiveIntegerField(default=0)
    # {source: rows} the build read, for the Status page's data basis (source_counts())
    sources = models.JSONField(default=dict)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["year", "month"], name="eos_wrapped_snapshotmonth_year_month")]

    @property
    def outdated(self):
        return self.format < SNAPSHOT_FORMAT


class OrePrice(models.Model):
    """The last known Jita buy price of an ore; corptools has no ore prices, and its tables are only ever read."""

    type_id = models.PositiveIntegerField(primary_key=True)
    price = models.DecimalField(max_digits=20, decimal_places=2)

    class Meta:
        default_permissions = ()


class ActiveYear(models.Model):
    """A year open to everyone; a year without a row opens for the status permission only."""

    year = models.PositiveSmallIntegerField(primary_key=True)

    class Meta:
        default_permissions = ()


class Share(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    year = models.PositiveSmallIntegerField()
    shared_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["user", "year"], name="eos_wrapped_share_user_year")]


class PublicRanking(models.Model):
    """A ranking category that names every player, shared or not; a category without a row does not."""

    # as in review.LABELS
    key = models.CharField(max_length=32, primary_key=True)

    class Meta:
        default_permissions = ()


class ZkillKill(models.Model):
    """A killmail as seen by one of our characters.

    One row per character, not per main: the main can change. A main counts
    a killmail once (DISTINCT killmail_id), however many of its alts are on it.
    """

    killmail_id = models.PositiveIntegerField()
    killmail_hash = models.CharField(max_length=64)
    character_id = models.PositiveIntegerField()
    is_loss = models.BooleanField()
    killed_at = models.DateTimeField()
    value = models.BigIntegerField()
    # null when the killmail does not name them; no weapon on a loss
    ship_type_id = models.PositiveIntegerField(null=True, blank=True)
    weapon_type_id = models.PositiveIntegerField(null=True, blank=True)
    # the biggest kill names it; on a loss it is our own ship
    victim_ship_type_id = models.PositiveIntegerField(null=True, blank=True)
    # zKillboard's own verdict
    solo = models.BooleanField(null=True, blank=True)
    # whose kill it was, to leave out blues; 0 when the killmail does not name them.
    # The last columns added: null means fetched before, so the next fetch takes the killmail again
    victim_character_id = models.PositiveIntegerField(null=True, blank=True)
    victim_corporation_id = models.PositiveIntegerField(null=True, blank=True)
    victim_alliance_id = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["killmail_id", "character_id"], name="eos_wrapped_zkillkill_km_char")
        ]
        indexes = [models.Index(fields=["character_id", "killed_at"])]


class ZkillCharacter(models.Model):
    """The last zKillboard fetch of one character.

    ZkillKill alone cannot tell a character without kills from one that was
    never fetched.
    """

    character_id = models.PositiveIntegerField(primary_key=True)
    fetched_at = models.DateTimeField(null=True, blank=True)
    # set while the last attempt failed, cleared by the next success
    failed_at = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=254, blank=True, default="")

    class Meta:
        default_permissions = ()


class ZkillRun(models.Model):
    """One run of the fetch_zkill chain, from the first batch to the last."""

    DONE = "done"
    STOPPED = "stopped"

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # the last character_id handled; the chain goes through them in order
    position = models.PositiveIntegerField(default=0)
    paused_until = models.DateTimeField(null=True, blank=True)
    # pauses since the last character zKillboard answered for
    pauses = models.PositiveSmallIntegerField(default=0)
    result = models.CharField(max_length=16, blank=True, default="")

    class Meta:
        default_permissions = ()
