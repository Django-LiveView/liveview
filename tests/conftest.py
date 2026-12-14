"""Shared fixtures for the Django LiveView test suite."""

import pytest

from liveview import liveview_registry
from liveview.decorators import LiveviewHandlerRegistry

try:
    from channels.layers import channel_layers
except ImportError:  # only the realtime extra is installed
    channel_layers = None

try:
    import django_asgi_realtime  # noqa: F401
except ImportError:  # Python < 3.12, or only the channels extra is installed
    collect_ignore = ["test_realtime.py", "test_without_channels.py"]


class FakeConsumer:
    """Consumer double that records every message sent with send_json."""

    def __init__(self):
        self.sent = []

    def send_json(self, data):
        self.sent.append(data)


@pytest.fixture
def consumer():
    return FakeConsumer()


@pytest.fixture
def registry():
    """An empty, isolated handler registry."""
    return LiveviewHandlerRegistry()


@pytest.fixture(autouse=True)
def isolated_global_registry():
    """Restore the global registry after each test, keeping discovered handlers."""
    handlers = dict(liveview_registry._handlers)
    middleware = list(liveview_registry._middleware)
    yield liveview_registry
    liveview_registry._handlers.clear()
    liveview_registry._handlers.update(handlers)
    liveview_registry._middleware[:] = middleware


@pytest.fixture(autouse=True)
def fresh_channel_layer():
    """Start every test with an empty in-memory channel layer."""
    if channel_layers is None:
        yield
        return
    channel_layers.backends.clear()
    yield
    channel_layers.backends.clear()


@pytest.fixture
def application():
    from channels.routing import URLRouter

    from liveview.routing import get_liveview_urlpatterns

    return URLRouter(get_liveview_urlpatterns())


@pytest.fixture
def make_communicator(application):
    """Factory of WebSocket communicators pointing to a room."""

    from channels.testing import WebsocketCommunicator

    def factory(room="test-room"):
        return WebsocketCommunicator(application, f"/ws/liveview/{room}/")

    return factory


@pytest.fixture
async def communicator(make_communicator):
    """A connected WebSocket communicator, disconnected on teardown."""
    communicator = make_communicator()
    connected, _ = await communicator.connect()
    assert connected
    yield communicator
    await communicator.disconnect()
