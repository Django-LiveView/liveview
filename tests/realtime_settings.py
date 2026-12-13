"""Settings for a separate worker process in the django-realtime tests."""

import os

from tests.settings import *

PUBSUB = {
    "default": {
        "BACKEND": "django_realtime.pubsub.backends.sqlite.SQLitePubSub",
        "LOCATION": os.environ["LIVEVIEW_TEST_PUBSUB_FILE"],
    }
}
LIVEVIEW_TRANSPORT = "realtime"
