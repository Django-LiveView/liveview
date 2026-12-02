"""A client that leaves while its message is handled is not an application error."""

import asyncio
import logging
import threading

import pytest

from liveview import liveview_handler, send
from liveview.connections import call_from_thread, is_client_disconnected


class ClientDisconnected(OSError):
    """Same name and base as uvicorn.protocols.utils.ClientDisconnected."""


class ConnectionClosedOK(Exception):
    """Same name as websockets.exceptions.ConnectionClosedOK."""


@pytest.fixture
def connection_loop():
    """An event loop running in its own thread, like the one of a connection."""
    loop = asyncio.new_event_loop()
    runner = threading.Thread(target=loop.run_forever, daemon=True)
    runner.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    runner.join()
    loop.close()


def chained_disconnect():
    """A send failure caused by a closed socket, as uvicorn raises it."""
    try:
        raise ConnectionClosedOK("received 1001 (going away)")
    except ConnectionClosedOK as closed:
        try:
            raise RuntimeError("send failed") from closed
        except RuntimeError as error:
            return error


@pytest.mark.parametrize(
    "error",
    [
        ClientDisconnected(),
        ConnectionClosedOK("received 1001 (going away)"),
        BrokenPipeError(),
        ConnectionResetError(),
        chained_disconnect(),
    ],
)
def test_disconnection_errors_are_recognised(error):
    # Given / When
    result = is_client_disconnected(error)

    # Then
    assert result is True


@pytest.mark.parametrize("error", [RuntimeError("boom"), ValueError(), KeyError("x")])
def test_application_errors_are_not_disconnections(error):
    # Given / When
    result = is_client_disconnected(error)

    # Then
    assert result is False


def test_handler_does_not_reply_to_a_client_that_left(registry):
    # Given
    class GoneConsumer:
        def __init__(self):
            self.attempts = 0

        def send_json(self, data):
            self.attempts += 1
            raise ClientDisconnected()

    consumer = GoneConsumer()

    @registry.register("render")
    def render(consumer, content):
        consumer.send_json({"html": "late"})

    # When / Then
    with pytest.raises(ClientDisconnected):
        registry.get_handler("render")(consumer, {})
    assert consumer.attempts == 1


async def test_consumer_logs_a_departed_client_as_debug(communicator, caplog):
    # Given
    @liveview_handler("too_late")
    def too_late(consumer, content):
        raise ClientDisconnected()

    caplog.set_level(logging.DEBUG, logger="liveview")

    # When
    await communicator.send_json_to({"function": "too_late"})
    await communicator.receive_nothing()

    # Then
    levels = {r.levelname for r in caplog.records if "too_late" in r.getMessage()}
    assert levels == {"DEBUG"}


def test_send_to_a_client_that_left_is_dropped(caplog):
    # Given
    class GoneConsumer:
        def send_json(self, data):
            raise ClientDisconnected()

    caplog.set_level(logging.DEBUG, logger="liveview")

    # When
    send(GoneConsumer(), {"html": "late"})

    # Then
    assert [r.levelname for r in caplog.records] == ["DEBUG"]


def test_send_still_raises_application_errors():
    # Given
    class BrokenConsumer:
        def send_json(self, data):
            raise ValueError("not serializable")

    # When / Then
    with pytest.raises(ValueError, match="not serializable"):
        send(BrokenConsumer(), {"html": "x"})


def test_thread_sending_to_a_client_that_left_ends_cleanly(connection_loop):
    # Given
    class GoneAsyncConsumer:
        async def send_json(self, data):
            raise ClientDisconnected()

    consumer = GoneAsyncConsumer()
    consumer.liveview_loop = connection_loop
    errors = []
    previous_hook = threading.excepthook
    threading.excepthook = errors.append

    # When
    try:
        worker = threading.Thread(target=send, args=(consumer, {"html": "late"}))
        worker.start()
        worker.join()
    finally:
        threading.excepthook = previous_hook

    # Then
    assert errors == []


def test_call_from_thread_errors_do_not_mention_the_event_loop(connection_loop):
    # Given
    class FailingConsumer:
        async def fail(self):
            raise ValueError("boom")

    consumer = FailingConsumer()
    consumer.liveview_loop = connection_loop
    raised = []

    def worker():
        try:
            call_from_thread(consumer, consumer.fail)
        except ValueError as error:
            raised.append(error)

    # When
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    # Then
    assert len(raised) == 1
    assert raised[0].__context__ is None
