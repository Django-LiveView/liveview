import asyncio
import inspect
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from asgiref.sync import async_to_sync
from django.conf import settings

logger = logging.getLogger(__name__)

# Group every LiveView consumer joins on connect (see LIVEVIEW_BROADCAST_GROUP)
BROADCAST_GROUP = "broadcast"


# Exceptions raised when sending to a client that already closed the socket.
# Matched by name, so the package does not depend on uvicorn or websockets:
# uvicorn.protocols.utils.ClientDisconnected, websockets.exceptions.ConnectionClosed*
# and django_asgi_realtime.websocket.WebSocketDisconnect
_DISCONNECT_NAMES = frozenset(
    {
        "ClientDisconnected",
        "ConnectionClosed",
        "ConnectionClosedOK",
        "ConnectionClosedError",
        "WebSocketDisconnect",
    }
)


def is_client_disconnected(error: BaseException) -> bool:
    """
    True if the error means the client left (closed tab, navigated away).

    It happens when a reply is sent after the browser closed the socket: there
    is nobody left to answer, so it is not an application error. The whole
    exception chain is checked, because servers wrap the original error.
    """
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, (BrokenPipeError, ConnectionResetError)):
            return True
        if any(cls.__name__ in _DISCONNECT_NAMES for cls in type(current).__mro__):
            return True
        current = current.__cause__ or current.__context__
    return False


def get_broadcast_group() -> str | None:
    """
    Return the group every consumer joins to receive broadcasts.

    Configurable with the LIVEVIEW_BROADCAST_GROUP setting. Set it to None to
    disable the global group: consumers then skip the extra group_add and
    group_discard on every connection, and broadcasting to all is not available.
    """
    return getattr(settings, "LIVEVIEW_BROADCAST_GROUP", BROADCAST_GROUP)


def call_from_thread(
    consumer: Any, func: Callable[..., Coroutine[Any, Any, Any]], *args: Any
) -> Any:
    """
    Run a coroutine function of an async consumer from synchronous code.

    Handlers run in a worker thread, and they may start their own threads (for
    example, to remove a notification after a few seconds). The coroutine must
    run on the event loop that owns the connection: run elsewhere, the message
    is queued without waking that loop and arrives late or never.
    """
    loop = getattr(consumer, "liveview_loop", None)
    if loop is not None and loop.is_running() and not _has_running_loop():
        # A thread without a running loop: hand the work to the connection
        return asyncio.run_coroutine_threadsafe(func(*args), loop).result()
    return async_to_sync(func)(*args)


def _has_running_loop() -> bool:
    """
    True if the current thread runs an event loop.

    Checked outside the caller's except block: otherwise every error raised by
    the coroutine would carry a misleading "no running event loop" context.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


def broadcast_event(data: dict[str, Any]) -> dict[str, Any]:
    """
    Channel layer event delivered to every consumer of a group.

    The message is serialized here, once, instead of once per receiving consumer.
    """
    return {"type": "broadcast_message", "text": json.dumps(data)}


def send(consumer: Any, data: dict[str, Any], broadcast: bool = False) -> None:
    """
    Send a message to the consumer or broadcast it to all connected clients.

    Args:
        consumer: The WebSocket consumer instance to send the message to. It can
            be None when broadcasting (e.g. from a background task).
        data: A dictionary containing the message data to be sent.
        broadcast: If True, sends the message to all connected clients;
            otherwise, sends it to the specified consumer.

    A message for a client that already closed the socket is dropped and
    logged at debug level. It is common in threads started by a handler (for
    example, a notification removed after a few seconds): the visitor may have
    left in the meantime, and an uncaught error would end the thread with a
    traceback.
    """
    if not broadcast:
        if consumer is None:
            raise ValueError("Consumer cannot be None when not broadcasting.")
        try:
            if inspect.iscoroutinefunction(consumer.send_json):
                # Async consumers: handlers and their threads are not on the loop
                call_from_thread(consumer, consumer.send_json, data)
            else:
                consumer.send_json(data)
        except Exception as error:
            if not is_client_disconnected(error):
                raise
            logger.debug("Message not delivered: the client disconnected")
        return

    # Use the consumer method if available
    if consumer is not None and hasattr(consumer, "broadcast_to_all"):
        consumer.broadcast_to_all(data)
        return

    if getattr(settings, "LIVEVIEW_TRANSPORT", "channels") == "realtime":
        # Experimental django-asgi-realtime transport: works from any thread or
        # process without a channel layer (see liveview.realtime).
        from liveview.realtime import broadcast as realtime_broadcast

        realtime_broadcast(data)
        return

    # Fallback: send directly through the channel layer
    group = getattr(consumer, "broadcast_group", get_broadcast_group())
    try:
        if not group:
            raise RuntimeError(
                "The broadcast group is disabled (LIVEVIEW_BROADCAST_GROUP = None)."
            )
        # Imported here: Channels is optional (the channels extra)
        from channels.layers import get_channel_layer

        channel_layer = get_channel_layer()
        if channel_layer is None:
            raise RuntimeError("No channel layer configured (CHANNEL_LAYERS).")
        async_to_sync(channel_layer.group_send)(group, broadcast_event(data))
    except Exception:
        logger.exception("Error sending broadcast message")
        if consumer is None:
            raise
        # As fallback, send only to current consumer
        send(consumer, data)
