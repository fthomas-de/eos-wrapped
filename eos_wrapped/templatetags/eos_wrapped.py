from django import template
from django.template.defaultfilters import floatformat

from allianceauth.eveonline.evelinks import eveimageserver

from eos_wrapped import __version__

register = template.Library()


@register.simple_tag
def app_version():
    return __version__


@register.filter
def is_in(value, container):
    # an include takes filters, but no "in"
    return value in container


@register.filter
def item_icon_url(type_id, name):
    """Icon of an item, size 32; the image server has none for blueprints and formulas under "icon"."""
    url = eveimageserver.type_icon_url(type_id, 32)
    return url.replace("/icon", "/bp") if str(name).endswith((" Blueprint", " Reaction Formula")) else url


@register.filter
def dotted(value):
    """A whole number grouped with dots (1.234.567) in every language, by the user's choice."""
    # floatformat keeps Django's rounding and turns what is not a number into ""
    whole = floatformat(value, "0")
    return f"{int(whole):,}".replace(",", ".") if whole else whole
