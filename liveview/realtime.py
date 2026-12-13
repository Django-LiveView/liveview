"""
Experimental: Django LiveView on django-asgi-realtime, without Channels.

The handler API does not change (``send()``, ``consumer.scope["user"]``,
``broadcast_to_all``...). What changes underneath:

- The websocket is served by django-asgi-realtime (a view in urls.py, Django's
  middleware, sessions and authentication).
- LiveView groups become pub/sub topics (django-asgi-realtime's PUBSUB setting):
  a broadcast is encoded once per process instead of going through the
  Channels layer once per consumer.
- Sending from background code (threads started by a handler, task workers,
  management commands) works without a channel layer: see ``broadcast()``,
  ``send_to_room()`` and ``send_to_user()``.

Install with ``pip install "django-liveview[realtime]"``.

Settings::

    INSTALLED_APPS = ["django_asgi_realtime", ..., "liveview"]
    PUBSUB = {"default": {...}}          # Redis, PostgreSQL or SQLite across processes
    LIVEVIEW_TRANSPORT = "realtime"     # send(None, ..., broadcast=True) uses PUBSUB

    # urls.py
    from liveview.realtime import liveview_path

    urlpatterns = [liveview_path()]
"""

import asyncio
import logging
from collections.abc import Coroutine
from typing import Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django.urls import URLPattern, path
from django_asgi_realtime.consumers import WebSocketConsumer
from django_asgi_realtime.pubsub import apublish, publish

from liveview.connections import BROADCAST_GROUP
from liveview.consumers import (
    broadcast_disabled_error,
    convert_keys_to_snake_case,
    log_handler_failure,
    resolve_broadcast_group,
    unknown_function_message,
)
from liveview.decorators import liveview_registry

logger = logging.getLogger(__name__)

TOPIC_PREFIX = "liveview:"

# The event loop that serves the websockets of this process, set by the first
# consumer. Threads without a loop hand their publishes to it, so the memory
# backend works too (a new loop would never reach the subscribers).
_server_loop: asyncio.AbstractEventLoop | None = None


def topic(group: str) -> str:
    return TOPIC_PREFIX + group


def room_group(room_name: str) -> str:
    return f"room_{room_name}"


def user_group(user_id: Any) -> str:
    return f"user_{user_id}"


def _pubsub_alias() -> str:
    return getattr(settings, "LIVEVIEW_PUBSUB", "default")


def _running_loop() -> asyncio.AbstractEventLoop | None:
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None


# Publishing, from anywhere.


async def apublish_to_group(group: str, data: dict[str, Any]) -> None:
    await apublish(topic(group), data, using=_pubsub_alias())


def publish_to_group(group: str, data: dict[str, Any]) -> None:
    """
    Send ``data`` to every client in ``group``, from synchronous code.

    Works in a handler, in a thread started by a handler, in a task worker or
    in a management command. In another process, PUBSUB must be a backend
    that crosses processes (Redis, PostgreSQL, SQLite, database).
    """
    if _running_loop() is not None:
        raise RuntimeError("Inside the event loop use 'await apublish_to_group()'.")
    loop = _server_loop
    if loop is not None and loop.is_running():
        # A thread of the server process: let the server's loop publish.
        future = asyncio.run_coroutine_threadsafe(apublish_to_group(group, data), loop)
        future.result()
        return
    # Another process (worker, command): a short-lived pub/sub connection.
    publish(topic(group), data, using=_pubsub_alias())


def broadcast(data: dict[str, Any]) -> None:
    """Send ``data`` to every connected client (the global broadcast group)."""
    group = resolve_broadcast_group(RealtimeLiveViewConsumer)
    if not group:
        raise broadcast_disabled_error()
    publish_to_group(group, data)


def send_to_room(room_name: str, data: dict[str, Any]) -> None:
    """Send ``data`` to every client connected to ``room_name``."""
    publish_to_group(room_group(room_name), data)


def send_to_user(user: Any, data: dict[str, Any]) -> None:
    """Send ``data`` to every connection of ``user`` (a user or its pk)."""
    publish_to_group(user_group(getattr(user, "pk", user)), data)


# The consumer.


class RealtimeLiveViewConsumer(WebSocketConsumer):
    """
    The LiveView consumer on django-asgi-realtime. Handlers are the same ones
    registered with ``@liveview_handler`` and keep running synchronously, in
    django-asgi-realtime's bounded pool of threads, so they can use the ORM.
    """

    decode_json = True
    broadcast_group: str | None = BROADCAST_GROUP

    async def connect(self) -> None:
        global _server_loop
        self.liveview_loop = _server_loop = asyncio.get_running_loop()
        # AuthenticationMiddleware may be absent (it is optional for LiveView).
        user = await self.request.auser() if hasattr(self.request, "auser") else None
        self.room_name = self.kwargs["room_name"]
        self.room_group_name = room_group(self.room_name)
        self.broadcast_group = resolve_broadcast_group(type(self))
        self.user_group_name = (
            user_group(user.pk) if user is not None and user.is_authenticated else None
        )
        # Channels-style scope, for handlers that read consumer.scope.
        self.scope = {
            **self.websocket.scope,
            "user": user,
            "session": getattr(self.request, "session", None),
            "url_route": {"args": (), "kwargs": self.kwargs},
        }
        await self.websocket.accept()
        for group in self.liveview_groups():
            await self.listen(topic(group), using=_pubsub_alias())

    def liveview_groups(self) -> list[str]:
        """Groups this connection belongs to: room, broadcast and user."""
        groups = [self.room_group_name]
        if self.broadcast_group:
            groups.append(self.broadcast_group)
        if self.user_group_name:
            groups.append(self.user_group_name)
        return groups

    async def receive(self, message: Any) -> None:
        content = convert_keys_to_snake_case(message)
        function_name = content.get("function")
        handler = liveview_registry.get_handler(function_name)
        if handler is None:
            await self.send_json(unknown_function_message(function_name))
            logger.warning("Unknown LiveView function called: %s", function_name)
            return
        try:
            await sync_to_async(handler)(self, content)
        except Exception as error:  # noqa: BLE001 - any handler error
            # The client already got the error from the registry.
            log_handler_failure(function_name, error)

    async def send_json(self, data: dict[str, Any]) -> None:
        """
        A coroutine function, so liveview.send() hands sends from handler
        threads to ``liveview_loop``, exactly as with AsyncLiveViewConsumer.
        """
        await self.websocket.send_json(data)

    # Synchronous helpers, for handlers and the threads they start.

    def send_to_group(self, group_name: str, message: dict[str, Any]) -> None:
        self._from_thread(apublish_to_group(group_name, message))

    def broadcast_to_all(self, message: dict[str, Any]) -> None:
        if not self.broadcast_group:
            raise broadcast_disabled_error()
        self.send_to_group(self.broadcast_group, message)

    # Asynchronous helpers, for code running on the event loop.

    async def asend_to_group(self, group_name: str, message: dict[str, Any]) -> None:
        await apublish_to_group(group_name, message)

    async def abroadcast_to_all(self, message: dict[str, Any]) -> None:
        if not self.broadcast_group:
            raise broadcast_disabled_error()
        await self.asend_to_group(self.broadcast_group, message)

    def _from_thread(self, coro: Coroutine[Any, Any, None]) -> None:
        if _running_loop() is not None:
            coro.close()
            raise RuntimeError("Inside the event loop use the async helpers.")
        asyncio.run_coroutine_threadsafe(coro, self.liveview_loop).result()


def liveview_path(
    route: str = "ws/liveview/<str:room_name>/",
    consumer: type[RealtimeLiveViewConsumer] = RealtimeLiveViewConsumer,
) -> URLPattern:
    """The LiveView websocket route for urls.py (instead of Channels' routing)."""
    return path(route, consumer.as_view())
