"""A client that leaves while its message is handled is not an application error."""

import logging

import pytest

from liveview import liveview_handler
from liveview.connections import is_client_disconnected


class ClientDisconnected(OSError):
    """Same name and base as uvicorn.protocols.utils.ClientDisconnected."""


class ConnectionClosedOK(Exception):
    """Same name as websockets.exceptions.ConnectionClosedOK."""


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
