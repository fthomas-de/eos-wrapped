from django.utils.translation import gettext_lazy as _

from allianceauth import hooks
from allianceauth.services.hooks import MenuItemHook, UrlHook

from . import urls
from .views import dashboard_story


class WrappedMenuItem(MenuItemHook):
    def __init__(self):
        MenuItemHook.__init__(self, _("Wrapped"), "fa-solid fa-gift", "eos_wrapped:index", navactive=["eos_wrapped:"])

    def render(self, request):
        if request.user.has_perm("eos_wrapped.basic_access"):
            return MenuItemHook.render(self, request)
        return ""


@hooks.register("menu_item_hook")
def register_menu():
    return WrappedMenuItem()


@hooks.register("url_hook")
def register_urls():
    return UrlHook(urls, "eos_wrapped", r"^eos_wrapped/")


@hooks.register("dashboard_hook")
def register_dashboard():
    # Alliance Auth's own widgets start at 0
    return hooks.DashboardItemHook(dashboard_story, -1)
