import asyncio
import logging
import re
from functools import lru_cache
from typing import Any

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.generic.websocket import (
    AsyncJsonWebsocketConsumer,
    JsonWebsocketConsumer,
)

from liveview.connections import (
    BROADCAST_GROUP,
    broadcast_event,
    call_from_thread,
    get_broadcast_group,
    is_client_disconnected,
    send,
)
from liveview.decorators import liveview_registry

logger = logging.getLogger(__name__)

_WORD_BOUNDARY = re.compile("(.)([A-Z][a-z]+)")
_LOWER_TO_UPPER = re.compile("([a-z0-9])([A-Z])")


@lru_cache(maxsize=1024)
def camel_to_snake(name: str) -> str:
    """Convert camelCase to snake_case"""
    s1 = _WORD_BOUNDARY.sub(r"\1_\2", name)
    return _LOWER_TO_UPPER.sub(r"\1_\2", s1).lower()


def convert_keys_to_snake_case(obj: Any) -> Any:
    """Recursively convert all keys in a dictionary from camelCase to snake_case"""
    if isinstance(obj, dict):
        return {
            camel_to_snake(key): convert_keys_to_snake_case(value)
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [convert_keys_to_snake_case(item) for item in obj]
    return obj


def resolve_broadcast_group(consumer_class: type[Any]) -> str | None:
    """
    Broadcast group of a consumer class.

    A subclass that sets its own broadcast_group keeps it; otherwise the
    LIVEVIEW_BROADCAST_GROUP setting decides (None disables the global group).
    """
    if consumer_class.broadcast_group != BROADCAST_GROUP:
        return consumer_class.broadcast_group  # type: ignore[no-any-return]
    return get_broadcast_group()


def unknown_function_message(function_name: Any) -> dict[str, Any]:
    return {
        "error": f"Unknown function: {function_name}",
        "available_functions": liveview_registry.list_functions(),
    }


def log_handler_failure(function_name: Any, error: Exception) -> None:
    """Log a failed handler; a client that already left is not an error."""
    if is_client_disconnected(error):
        logger.debug(
            "LiveView handler '%s' could not reply: the client disconnected",
            function_name,
        )
    else:
        logger.exception("LiveView handler '%s' failed", function_name)


def broadcast_disabled_error() -> RuntimeError:
    return RuntimeError(
        "Broadcasting to all is disabled (LIVEVIEW_BROADCAST_GROUP = None)."
    )


class LiveViewConsumer(JsonWebsocketConsumer):  # type: ignore[misc]
    """
    Consumer for handling live view updates via WebSocket.

    Every connection of a process shares one thread (Django Channels runs sync
    consumers in a single-thread executor). For many concurrent clients or
    frequent broadcasts, AsyncLiveViewConsumer delivers messages without it.
    """

    broadcast_group: str | None = BROADCAST_GROUP

    def connect(self) -> None:
        self.room_name = self.scope["url_route"]["kwargs"]["room_name"]
        self.room_group_name = f"room_{self.room_name}"
        self.broadcast_group = resolve_broadcast_group(type(self))
        for group in self.liveview_groups():
            async_to_sync(self.channel_layer.group_add)(group, self.channel_name)

        self.accept()

    def disconnect(self, close_code: int) -> None:
        """
        Handle disconnection from the WebSocket.
        Clean up group memberships.
        """
        for group in self.liveview_groups():
            async_to_sync(self.channel_layer.group_discard)(group, self.channel_name)

    def liveview_groups(self) -> list[str]:
        """Groups this connection belongs to: its room and the broadcast group."""
        groups = []
        room_group = getattr(self, "room_group_name", None)
        if room_group:
            groups.append(room_group)
        if self.broadcast_group:
            groups.append(self.broadcast_group)
        return groups

    def receive_json(self, content: Any, **kwargs: Any) -> None:
        """
        Handle incoming JSON messages from the WebSocket.
        """
        # Convert all keys from camelCase to snake_case
        content = convert_keys_to_snake_case(content)

        function_name = content.get("function")
        handler = liveview_registry.get_handler(function_name)

        if handler:
            try:
                handler(self, content)
            except Exception as error:  # noqa: BLE001 - any handler error
                # The client already got the error from the registry. Keep the
                # connection open: closing it would force a reconnection.
                log_handler_failure(function_name, error)
        else:
            send(self, unknown_function_message(function_name))
            logger.warning("Unknown LiveView function called: %s", function_name)

    def broadcast_message(self, event: dict[str, Any]) -> None:
        """
        Handle broadcast messages sent to the group
        """
        if "text" in event:
            # Already serialized once by the sender
            self.send(text_data=event["text"])
        else:
            # Events built by hand: {"type": "broadcast_message", "message": {...}}
            self.send_json(event["message"])

    def send_to_group(self, group_name: str, message: dict[str, Any]) -> None:
        """
        Helper method to send messages to a specific group
        """
        async_to_sync(self.channel_layer.group_send)(
            group_name, broadcast_event(message)
        )

    def broadcast_to_all(self, message: dict[str, Any]) -> None:
        """
        Helper method to broadcast to all clients
        """
        if not self.broadcast_group:
            raise broadcast_disabled_error()
        self.send_to_group(self.broadcast_group, message)


class AsyncLiveViewConsumer(AsyncJsonWebsocketConsumer):  # type: ignore[misc]
    """
    Asynchronous version of LiveViewConsumer, with the same handler API.

    Handlers stay synchronous (they can use the ORM): each one runs in a worker
    thread through database_sync_to_async. Broadcasts and replies are delivered
    on the event loop, without passing through that thread, which makes
    broadcasting to many clients considerably faster.

    Inside a handler, send messages with liveview.send() or the helpers of this
    class; consumer.send_json() is a coroutine here.
    """

    broadcast_group: str | None = BROADCAST_GROUP

    async def connect(self) -> None:
        # Loop that owns this connection: sends from other threads run here
        self.liveview_loop = asyncio.get_running_loop()
        self.room_name = self.scope["url_route"]["kwargs"]["room_name"]
        self.room_group_name = f"room_{self.room_name}"
        self.broadcast_group = resolve_broadcast_group(type(self))
        for group in self.liveview_groups():
            await self.channel_layer.group_add(group, self.channel_name)

        await self.accept()

    async def disconnect(self, close_code: int) -> None:
        for group in self.liveview_groups():
            await self.channel_layer.group_discard(group, self.channel_name)

    def liveview_groups(self) -> list[str]:
        """Groups this connection belongs to: its room and the broadcast group."""
        groups = []
        room_group = getattr(self, "room_group_name", None)
        if room_group:
            groups.append(room_group)
        if self.broadcast_group:
            groups.append(self.broadcast_group)
        return groups

    async def receive_json(self, content: Any, **kwargs: Any) -> None:
        content = convert_keys_to_snake_case(content)

        function_name = content.get("function")
        handler = liveview_registry.get_handler(function_name)

        if handler:
            try:
                await database_sync_to_async(handler)(self, content)
            except Exception as error:  # noqa: BLE001 - any handler error
                log_handler_failure(function_name, error)
        else:
            await self.send_json(unknown_function_message(function_name))
            logger.warning("Unknown LiveView function called: %s", function_name)

    async def broadcast_message(self, event: dict[str, Any]) -> None:
        if "text" in event:
            await self.send(text_data=event["text"])
        else:
            await self.send_json(event["message"])

    # Synchronous helpers, for handlers and the threads they start

    def send_to_group(self, group_name: str, message: dict[str, Any]) -> None:
        call_from_thread(
            self, self.channel_layer.group_send, group_name, broadcast_event(message)
        )

    def broadcast_to_all(self, message: dict[str, Any]) -> None:
        if not self.broadcast_group:
            raise broadcast_disabled_error()
        self.send_to_group(self.broadcast_group, message)

    # Asynchronous helpers, for code running on the event loop

    async def asend_to_group(self, group_name: str, message: dict[str, Any]) -> None:
        await self.channel_layer.group_send(group_name, broadcast_event(message))

    async def abroadcast_to_all(self, message: dict[str, Any]) -> None:
        if not self.broadcast_group:
            raise broadcast_disabled_error()
        await self.asend_to_group(self.broadcast_group, message)
