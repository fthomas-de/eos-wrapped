from django.contrib import admin

from solo.admin import SingletonModelAdmin

from eos_wrapped.models import Share, Stat, WrappedConfiguration, ZkillKill

admin.site.register(WrappedConfiguration, SingletonModelAdmin)


class ReadOnlyAdmin(admin.ModelAdmin):
    """Rows written by the tasks: a hand edit would be overwritten or left stale by the next run."""

    # production has millions of rows: COUNT(*) over the whole table on every page is slow
    show_full_result_count = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Stat)
class StatAdmin(ReadOnlyAdmin):
    list_display = ("year", "month", "user", "character_name", "metric", "item_name", "value")
    list_filter = ("year", "month", "metric")
    list_select_related = ("user",)
    search_fields = ("character_name", "user__username")


@admin.register(Share)
class ShareAdmin(admin.ModelAdmin):
    list_display = ("user", "year", "shared_at")
    list_filter = ("year",)
    list_select_related = ("user",)
    search_fields = ("user__username",)

    # an admin may take a share back, but never share a page in a player's name
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(ZkillKill)
class ZkillKillAdmin(ReadOnlyAdmin):
    list_display = ("killmail_id", "character_id", "is_loss", "killed_at", "value")
    list_filter = ("is_loss",)
    date_hierarchy = "killed_at"
    search_fields = ("killmail_id", "character_id")
