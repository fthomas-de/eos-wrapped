from django.contrib import admin

from solo.admin import SingletonModelAdmin

from eos_wrapped.models import Share, Stat, WrappedConfiguration, ZkillKill

admin.site.register(WrappedConfiguration, SingletonModelAdmin)


@admin.register(Stat)
class StatAdmin(admin.ModelAdmin):
    list_display = ("year", "month", "user", "character_name", "metric", "item_name", "value")
    list_filter = ("year", "month", "metric")
    search_fields = ("character_name", "user__username")


@admin.register(Share)
class ShareAdmin(admin.ModelAdmin):
    list_display = ("user", "year", "shared_at")
    list_filter = ("year",)


@admin.register(ZkillKill)
class ZkillKillAdmin(admin.ModelAdmin):
    list_display = ("killmail_id", "character_id", "is_loss", "killed_at", "value")
    list_filter = ("is_loss",)
    search_fields = ("killmail_id", "character_id")
