"""
Django LiveView template tags.

Usage:
    {% load liveview %}
    <html data-room="{% liveview_room_uuid %}">
"""

from uuid import uuid4

from django import template

register = template.Library()


@register.simple_tag
def liveview_room_uuid():
    """
    Generate a random UUID for data-room attribute.

    Returns a hexadecimal UUID (without hyphens) suitable for use as a
    WebSocket room identifier. This ensures each page load gets a unique
    room ID, preventing room enumeration attacks.

    Do not use it in pages served from a cache (nginx, a CDN): every visitor
    of the cached page would share its room. Leave data-room out instead and
    the client generates a random room per tab.

    Example:
        {% load liveview %}
        <html lang="en" data-room="{% liveview_room_uuid %}">

    Returns:
        str: A random hexadecimal UUID (e.g., "a1b2c3d4e5f6...")
    """
    return uuid4().hex
