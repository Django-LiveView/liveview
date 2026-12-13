"""Settings for a project that uses LiveView on django-asgi-realtime only."""

SECRET_KEY = "unit-tests-only"
DEBUG = False
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django_asgi_realtime",
    "liveview",
]

ROOT_URLCONF = "tests.realtime_urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

PUBSUB = {
    "default": {"BACKEND": "django_asgi_realtime.pubsub.backends.memory.MemoryPubSub"}
}
LIVEVIEW_TRANSPORT = "realtime"

USE_TZ = True
