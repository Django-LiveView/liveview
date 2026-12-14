import json

from liveview import liveview_handler, send


def echo(consumer, content, label):
    """Send back what the handler received, for the browser tests."""
    payload = {"label": label, "function": content["function"], "data": content["data"]}
    send(consumer, {"target": "#echo", "html": json.dumps(payload, sort_keys=True)})


@liveview_handler("echo_init")
def echo_init(consumer, content):
    echo(consumer, content, "init")


@liveview_handler("echo_key")
def echo_key(consumer, content):
    echo(consumer, content, "key")


@liveview_handler("echo_data")
def echo_data(consumer, content):
    echo(consumer, content, "data")
