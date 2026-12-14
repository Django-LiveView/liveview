"""
The django-asgi-realtime transport works without Django Channels installed.

Each test runs in its own process where importing channels, channels_redis or
daphne fails, as in a project that installed django-liveview[realtime] only.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Makes every import of the Channels stack fail, as if it were not installed.
BLOCK_CHANNELS = """
import importlib.abc
import sys

BLOCKED = ("channels", "channels_redis", "daphne")


class BlockChannels(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


sys.meta_path.insert(0, BlockChannels())

import django

django.setup()
"""

END_TO_END = """
import asyncio
import threading

from django_asgi_realtime.handler import RealtimeASGIHandler
from django_asgi_realtime.testing import WebSocketTestSession

from liveview import liveview_handler, send


@liveview_handler("say_hello")
def say_hello(consumer, content):
    send(consumer, {"html": f"Hi {content['data']['name']}"})


@liveview_handler("shout")
def shout(consumer, content):
    send(consumer, {"html": "for everyone"}, broadcast=True)


@liveview_handler("later")
def later(consumer, content):
    thread = threading.Thread(target=send, args=(consumer, {"html": "from a thread"}))
    thread.start()


async def main():
    app = RealtimeASGIHandler()
    path = "/ws/liveview/{}/"
    async with (
        WebSocketTestSession(app, path.format("a")) as alice,
        WebSocketTestSession(app, path.format("b")) as bob,
    ):
        await alice.send_json({"function": "say_hello", "data": {"name": "Ada"}})
        print(await alice.receive_json())
        await alice.send_json({"function": "shout", "data": {}})
        print(await alice.receive_json(), await bob.receive_json())
        await alice.send_json({"function": "later", "data": {}})
        print(await alice.receive_json())
        await asyncio.to_thread(send, None, {"html": "news"}, True)
        print(await alice.receive_json(), await bob.receive_json())
    await app.shutdown()


asyncio.run(main())
loaded = sorted(
    name for name in sys.modules if name.split(".")[0] in BLOCKED
)
print("channels modules loaded:", loaded)
"""


def run_without_channels(code):
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "tests.realtime_only_settings",
        "PYTHONPATH": str(ROOT),
    }
    return subprocess.run(
        [sys.executable, "-c", BLOCK_CHANNELS + textwrap.dedent(code)],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_realtime_transport_runs_without_channels():
    # Given: a process where Channels cannot be imported.
    # When: handlers reply, broadcast and send from threads and from no consumer.
    completed = run_without_channels(END_TO_END)

    # Then
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.splitlines() == [
        "{'html': 'Hi Ada'}",
        "{'html': 'for everyone'} {'html': 'for everyone'}",
        "{'html': 'from a thread'}",
        "{'html': 'news'} {'html': 'news'}",
        "channels modules loaded: []",
    ]


@pytest.mark.parametrize(
    "module",
    [
        pytest.param("liveview", id="package"),
        pytest.param("liveview.connections", id="connections"),
        pytest.param("liveview.decorators", id="decorators"),
        pytest.param("liveview.protocol", id="protocol"),
        pytest.param("liveview.realtime", id="realtime"),
        pytest.param("liveview.templatetags.liveview", id="templatetags"),
    ],
)
def test_modules_import_without_channels(module):
    # Given / When
    completed = run_without_channels(f"import {module}")

    # Then
    assert completed.returncode == 0, completed.stderr


def test_channels_consumers_explain_which_extra_to_install():
    # Given / When
    completed = run_without_channels("import liveview.consumers")

    # Then
    assert completed.returncode != 0
    assert 'pip install "django-liveview[channels]"' in completed.stderr
