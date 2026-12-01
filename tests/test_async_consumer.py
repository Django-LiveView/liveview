"""Tests for AsyncLiveViewConsumer and the consumer selection of the routing."""

import threading
import time

import pytest
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator

from liveview import liveview_handler, send
from liveview.connections import BROADCAST_GROUP
from liveview.consumers import AsyncLiveViewConsumer, LiveViewConsumer
from liveview.routing import get_default_consumer, get_liveview_path


@pytest.fixture
def make_async_communicator():
    application = URLRouter([get_liveview_path(consumer=AsyncLiveViewConsumer)])

    def factory(room="test-room"):
        return WebsocketCommunicator(application, f"/ws/liveview/{room}/")

    return factory


@pytest.fixture
async def async_communicator(make_async_communicator):
    communicator = make_async_communicator()
    connected, _ = await communicator.connect()
    assert connected
    yield communicator
    await communicator.disconnect()


async def test_async_consumer_runs_sync_handlers(async_communicator):
    # Given
    message = {"function": "say_hello", "data": {"userName": "Ada"}}

    # When
    await async_communicator.send_json_to(message)
    response = await async_communicator.receive_json_from()

    # Then
    assert response == {"target": "#greeting", "html": "<p>Hello, Ada!</p>"}


async def test_async_consumer_reports_unknown_function(async_communicator):
    # Given
    message = {"function": "does_not_exist"}

    # When
    await async_communicator.send_json_to(message)
    response = await async_communicator.receive_json_from()

    # Then
    assert response["error"] == "Unknown function: does_not_exist"


async def test_async_consumer_broadcasts_to_every_client(make_async_communicator):
    # Given
    @liveview_handler("announce_async")
    def announce_async(consumer, content):
        send(consumer, {"html": "News!"}, broadcast=True)

    sender = make_async_communicator(room="room-a")
    listener = make_async_communicator(room="room-b")
    await sender.connect()
    await listener.connect()

    # When
    await sender.send_json_to({"function": "announce_async"})

    # Then
    assert await sender.receive_json_from() == {"html": "News!"}
    assert await listener.receive_json_from() == {"html": "News!"}
    await sender.disconnect()
    await listener.disconnect()


async def test_async_and_sync_consumers_share_broadcasts(
    make_async_communicator, make_communicator
):
    # Given
    @liveview_handler("announce_mixed")
    def announce_mixed(consumer, content):
        send(consumer, {"html": "Mixed"}, broadcast=True)

    async_client = make_async_communicator(room="room-a")
    sync_client = make_communicator(room="room-b")
    await async_client.connect()
    await sync_client.connect()

    # When
    await sync_client.send_json_to({"function": "announce_mixed"})

    # Then
    assert await async_client.receive_json_from() == {"html": "Mixed"}
    assert await sync_client.receive_json_from() == {"html": "Mixed"}
    await async_client.disconnect()
    await sync_client.disconnect()


async def test_async_consumer_sends_to_its_room_only(make_async_communicator):
    # Given
    @liveview_handler("notify_room_async")
    def notify_room_async(consumer, content):
        consumer.send_to_group(consumer.room_group_name, {"html": "Room only"})

    member = make_async_communicator(room="room-a")
    outsider = make_async_communicator(room="room-b")
    await member.connect()
    await outsider.connect()

    # When
    await member.send_json_to({"function": "notify_room_async"})

    # Then
    assert await member.receive_json_from() == {"html": "Room only"}
    assert await outsider.receive_nothing()
    await member.disconnect()
    await outsider.disconnect()


async def test_async_consumer_keeps_connection_after_handler_error(
    async_communicator,
):
    # Given
    @liveview_handler("explode_async")
    def explode_async(consumer, content):
        raise RuntimeError("boom")

    # When
    await async_communicator.send_json_to({"function": "explode_async"})
    error = await async_communicator.receive_json_from()
    await async_communicator.send_json_to(
        {"function": "say_hello", "data": {"userName": "Ada"}}
    )
    reply = await async_communicator.receive_json_from()

    # Then
    assert error["error"] == "Handler error: boom"
    assert reply["target"] == "#greeting"


async def test_async_consumer_async_helpers_broadcast(make_async_communicator):
    # Given
    client = make_async_communicator()
    await client.connect()
    consumer = AsyncLiveViewConsumer()
    consumer.channel_layer = get_channel_layer()
    consumer.broadcast_group = BROADCAST_GROUP

    # When
    await consumer.abroadcast_to_all({"html": "From the event loop"})

    # Then
    assert await client.receive_json_from() == {"html": "From the event loop"}
    await client.disconnect()


async def test_async_consumer_leaves_its_groups_on_disconnect(
    make_async_communicator,
):
    # Given
    client = make_async_communicator(room="room-a")
    await client.connect()

    # When
    await client.disconnect()

    # Then
    assert get_channel_layer().groups == {}


def test_default_consumer_is_sync():
    # Given / When
    consumer = get_default_consumer()

    # Then
    assert consumer is LiveViewConsumer


def test_async_consumer_setting_selects_async_consumer(settings):
    # Given
    settings.LIVEVIEW_ASYNC_CONSUMER = True

    # When
    consumer = get_default_consumer()

    # Then
    assert consumer is AsyncLiveViewConsumer


async def test_async_consumer_delivers_direct_sends_from_a_thread_at_once(
    make_async_communicator,
):
    # Given
    @liveview_handler("notify_from_thread")
    def notify_from_thread(consumer, content):
        def worker():
            time.sleep(0.05)
            send(consumer, {"html": "from a thread"})

        threading.Thread(target=worker).start()

    client = make_async_communicator()
    await client.connect()

    # When
    await client.send_json_to({"function": "notify_from_thread"})
    start = time.perf_counter()
    message = await client.receive_json_from(timeout=3)
    elapsed = time.perf_counter() - start

    # Then
    assert message == {"html": "from a thread"}
    assert elapsed < 1
    await client.disconnect()


async def test_async_consumer_broadcasts_from_a_thread(make_async_communicator):
    # Given
    @liveview_handler("broadcast_from_thread")
    def broadcast_from_thread(consumer, content):
        def worker():
            time.sleep(0.05)
            send(consumer, {"html": "everyone"}, broadcast=True)

        threading.Thread(target=worker).start()

    sender = make_async_communicator(room="room-a")
    listener = make_async_communicator(room="room-b")
    await sender.connect()
    await listener.connect()

    # When
    await sender.send_json_to({"function": "broadcast_from_thread"})

    # Then
    assert await listener.receive_json_from(timeout=1) == {"html": "everyone"}
    assert await sender.receive_json_from(timeout=1) == {"html": "everyone"}
    await sender.disconnect()
    await listener.disconnect()
