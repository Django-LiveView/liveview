"""Settings for a separate worker process in the django-asgi-realtime tests."""

import os

from tests.realtime_only_settings import *

PUBSUB = {
    "default": {
        "BACKEND": "django_asgi_realtime.pubsub.backends.sqlite.SQLitePubSub",
        "LOCATION": os.environ["LIVEVIEW_TEST_PUBSUB_FILE"],
    }
}
