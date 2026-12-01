"""
Helper functions for routing LiveView WebSocket connections.
"""

from collections.abc import Callable
from typing import Any, cast

from django.conf import settings
from django.urls import URLPattern, path

from liveview.consumers import AsyncLiveViewConsumer, LiveViewConsumer


def get_default_consumer() -> type[Any]:
    """
    Consumer used by the routing helpers.

    AsyncLiveViewConsumer when the LIVEVIEW_ASYNC_CONSUMER setting is True,
    LiveViewConsumer otherwise.
    """
    if getattr(settings, "LIVEVIEW_ASYNC_CONSUMER", False):
        return AsyncLiveViewConsumer
    return LiveViewConsumer


def get_liveview_path(
    route: str = "ws/liveview/<str:room_name>/",
    consumer: type[Any] | None = None,
) -> URLPattern:
    """
    Returns a URL pattern for LiveView WebSocket connections.

    Args:
        route: The URL route pattern. Default is 'ws/liveview/<str:room_name>/'
        consumer: Consumer class. Defaults to LiveViewConsumer, or
            AsyncLiveViewConsumer when LIVEVIEW_ASYNC_CONSUMER is True.

    Returns:
        A Django URL pattern for WebSocket routing.

    Example:
        # In your routing.py
        from liveview.routing import get_liveview_path

        websocket_urlpatterns = [
            get_liveview_path(),
        ]
    """
    consumer_class = consumer or get_default_consumer()
    asgi_app = cast(Callable[..., Any], consumer_class.as_asgi())
    return path(route, asgi_app)


def get_liveview_urlpatterns() -> list[URLPattern]:
    """
    Returns a list containing the default LiveView URL pattern.

    Returns:
        A list with the default LiveView WebSocket URL pattern.

    Example:
        # In your routing.py
        from liveview.routing import get_liveview_urlpatterns

        websocket_urlpatterns = get_liveview_urlpatterns()
    """
    return [get_liveview_path()]
