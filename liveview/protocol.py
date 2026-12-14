"""
What every LiveView transport shares: incoming message keys, handler errors
and the broadcast group. It does not depend on Channels, so the
django-asgi-realtime transport (liveview.realtime) can use it without it.
"""

import logging
import re
from functools import lru_cache
from typing import Any

from liveview.connections import (
    BROADCAST_GROUP,
    get_broadcast_group,
    is_client_disconnected,
)
from liveview.decorators import liveview_registry

logger = logging.getLogger("liveview.consumers")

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
