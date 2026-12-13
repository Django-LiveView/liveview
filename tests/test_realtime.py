"""Experimental transport: LiveView on django-asgi-realtime, without Channels."""

import asyncio
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from django.test import override_settings
from django_asgi_realtime.handler import RealtimeASGIHandler
from django_asgi_realtime.testing import WebSocketTestSession
from django_asgi_realtime.websocket import CloseCode, WebSocketDisconnect

from liveview import liveview_registry, send
from liveview.connections import is_client_disconnected
from liveview.realtime import broadcast, send_to_room, send_to_user

ROOT = Path(__file__).resolve().parent.parent
MEMORY = {
    "default": {"BACKEND": "django_asgi_realtime.pubsub.backends.memory.MemoryPubSub"}
}


@pytest.fixture
def handlers():
    """Register handlers for one test and remove them afterwards."""
    names = []

    def register(name):
        def decorator(func):
            names.append(name)
            return liveview_registry.register(name)(func)

        return decorator

    yield register
    for name in names:
        liveview_registry.unregister(name)


@pytest.fixture
async def app():
    with override_settings(
        ROOT_URLCONF="tests.realtime_urls",
        PUBSUB=MEMORY,
        LIVEVIEW_TRANSPORT="realtime",
    ):
        handler = RealtimeASGIHandler()
        yield handler
        # What the ASGI lifespan shutdown does in production.
        await handler.shutdown()


def connect(app, room="lobby"):
    return WebSocketTestSession(app, f"/ws/liveview/{room}/")


async def test_handler_replies_with_send(app, handlers):
    # Given
    @handlers("say_hello")
    def say_hello(consumer, content):
        send(consumer, {"target": "#greeting", "html": f"Hi {content['data']['name']}"})

    async with connect(app) as ws:
        # When
        await ws.send_json({"function": "say_hello", "data": {"name": "Ada"}})
        reply = await ws.receive_json()

    # Then
    assert reply == {"target": "#greeting", "html": "Hi Ada"}


async def test_handlers_receive_snake_case_keys_and_a_channels_like_scope(
    app, handlers
):
    # Given
    seen = {}

    @handlers("inspect")
    def inspect(consumer, content):
        seen["content"] = content
        seen["room"] = consumer.scope["url_route"]["kwargs"]["room_name"]
        send(consumer, {"ok": True})

    async with connect(app, "kitchen") as ws:
        # When
        await ws.send_json({"function": "inspect", "data": {"itemId": 7}})
        await ws.receive_json()

    # Then
    assert seen["content"]["data"] == {"item_id": 7}
    assert seen["room"] == "kitchen"


async def test_broadcast_reaches_every_room(app, handlers):
    # Given
    @handlers("shout")
    def shout(consumer, content):
        send(consumer, {"html": "for everyone"}, broadcast=True)

    async with connect(app, "a") as alice, connect(app, "b") as bob:
        # When
        await alice.send_json({"function": "shout", "data": {}})
        received = [await alice.receive_json(), await bob.receive_json()]

    # Then
    assert received == [{"html": "for everyone"}, {"html": "for everyone"}]


async def test_send_to_group_stays_in_the_room(app, handlers):
    # Given
    @handlers("room_news")
    def room_news(consumer, content):
        consumer.send_to_group(consumer.room_group_name, {"html": "room only"})

    async with connect(app, "a") as alice, connect(app, "b") as bob:
        # When
        await alice.send_json({"function": "room_news", "data": {}})
        mine = await alice.receive_json()

        # Then
        assert mine == {"html": "room only"}
        with pytest.raises(TimeoutError):
            await bob.receive_json(timeout=0.2)


async def test_thread_started_by_a_handler_can_send(app, handlers):
    # Given: a notification removed a moment later, from another thread.
    @handlers("notify")
    def notify(consumer, content):
        send(consumer, {"html": "saved"})

        def remove_later():
            time.sleep(0.05)
            send(consumer, {"html": ""})

        threading.Thread(target=remove_later).start()

    async with connect(app) as ws:
        # When
        await ws.send_json({"function": "notify", "data": {}})
        received = [await ws.receive_json(), await ws.receive_json()]

    # Then
    assert received == [{"html": "saved"}, {"html": ""}]


@pytest.mark.parametrize(
    "background_send",
    [
        pytest.param(
            lambda: send(None, {"html": "news"}, broadcast=True), id="send-none"
        ),
        pytest.param(lambda: broadcast({"html": "news"}), id="broadcast"),
        pytest.param(
            lambda: send_to_room("lobby", {"html": "news"}), id="send-to-room"
        ),
    ],
)
async def test_background_thread_without_consumer_can_send(app, background_send):
    # Given: a connected client and code that knows nothing about it.
    async with connect(app) as ws:
        await asyncio.sleep(0.05)

        # When
        await asyncio.to_thread(background_send)
        received = await ws.receive_json()

    # Then
    assert received == {"html": "news"}


async def test_send_to_user_skips_anonymous_connections(app):
    # Given: an anonymous client (no user group).
    async with connect(app) as ws:
        # When
        await asyncio.to_thread(send_to_user, 42, {"html": "private"})

        # Then
        with pytest.raises(TimeoutError):
            await ws.receive_json(timeout=0.2)


async def test_unknown_function_and_failing_handler_keep_the_connection(app, handlers):
    # Given
    @handlers("explode")
    def explode(consumer, content):
        raise ValueError("boom")

    async with connect(app) as ws:
        # When
        await ws.send_json({"function": "nope", "data": {}})
        unknown = await ws.receive_json()
        await ws.send_json({"function": "explode", "data": {}})
        failed = await ws.receive_json()
        await ws.send_json({"function": "nope", "data": {}})
        still_open = await ws.receive_json()

    # Then
    assert unknown["error"] == "Unknown function: nope"
    assert failed == {"error": "Handler error: boom", "function": "explode"}
    assert still_open["error"] == "Unknown function: nope"


async def test_a_separate_worker_process_can_send(tmp_path):
    # Given: a server process and a task worker sharing a SQLite pub/sub file.
    pubsub_file = str(tmp_path / "pubsub.sqlite3")
    sqlite = {
        "default": {
            "BACKEND": "django_asgi_realtime.pubsub.backends.sqlite.SQLitePubSub",
            "LOCATION": pubsub_file,
        }
    }
    with override_settings(
        ROOT_URLCONF="tests.realtime_urls", PUBSUB=sqlite, LIVEVIEW_TRANSPORT="realtime"
    ):
        app = RealtimeASGIHandler()
        async with connect(app, "orders") as ws:
            await asyncio.sleep(0.1)

            # When: the worker runs in its own process, with no event loop.
            worker = (
                "import django; django.setup(); "
                "from liveview import send; from liveview.realtime import send_to_room; "
                "send(None, {'html': 'to everyone'}, broadcast=True); "
                "send_to_room('orders', {'html': 'order 7 shipped'})"
            )
            env = {
                **os.environ,
                "DJANGO_SETTINGS_MODULE": "tests.realtime_settings",
                "LIVEVIEW_TEST_PUBSUB_FILE": pubsub_file,
                "PYTHONPATH": str(ROOT),
            }
            completed = await asyncio.to_thread(
                subprocess.run,
                [sys.executable, "-c", worker],
                env=env,
                capture_output=True,
            )
            received = [
                await ws.receive_json(timeout=3),
                await ws.receive_json(timeout=3),
            ]
        # What the ASGI lifespan shutdown does in production.
        await app.shutdown()

    # Then
    assert completed.returncode == 0, completed.stderr.decode()
    assert received == [{"html": "to everyone"}, {"html": "order 7 shipped"}]


def test_a_realtime_disconnect_is_a_departed_client():
    # Given: what django-asgi-realtime raises when sending to a closed socket.
    error = WebSocketDisconnect(CloseCode.GOING_AWAY)

    # When / Then
    assert is_client_disconnected(error)


async def test_send_to_a_realtime_client_that_left_is_dropped(caplog):
    # Given: a connection whose socket the client already closed.
    class DepartedConsumer:
        liveview_loop = asyncio.get_running_loop()

        async def send_json(self, data):
            raise WebSocketDisconnect(CloseCode.GOING_AWAY)

    caplog.set_level(logging.DEBUG, logger="liveview")

    # When: a handler thread replies.
    await asyncio.to_thread(send, DepartedConsumer(), {"html": "too late"})

    # Then: dropped and logged at debug level, not raised.
    assert [r.levelname for r in caplog.records] == ["DEBUG"]
