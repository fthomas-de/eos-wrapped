from django import template
from django.template.defaultfilters import floatformat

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
def dotted(value):
    """A whole number grouped with dots (1.234.567) in every language, by the user's choice."""
    # floatformat keeps Django's rounding and turns what is not a number into ""
    whole = floatformat(value, "0")
    return f"{int(whole):,}".replace(",", ".") if whole else whole
