from django.conf import settings
from django.db import models

from allianceauth.eveonline.models import EveAllianceInfo

from solo.models import SingletonModel


class General(models.Model):
    """Meta model for app permissions"""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = (("basic_access", "Can view their own yearly review"),)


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

    class Meta:
        default_permissions = ()
        indexes = [
            models.Index(fields=["year", "month"]),
            models.Index(fields=["user", "year", "metric"]),
            models.Index(fields=["year", "metric"]),
        ]


class Share(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    year = models.PositiveSmallIntegerField()
    shared_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["user", "year"], name="eos_wrapped_share_user_year")]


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

    class Meta:
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["killmail_id", "character_id"], name="eos_wrapped_zkillkill_km_char")
        ]
        indexes = [models.Index(fields=["character_id", "killed_at"])]
