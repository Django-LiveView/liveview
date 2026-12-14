# Quick Start Guide

This guide will help you set up Django LiveView in a new or existing Django project in less than 10 minutes.

Django LiveView runs on one of two transports, installed as an extra. Handlers, templates and the JavaScript client are the same with both:

- **Option A: [django-asgi-realtime](https://pypi.org/project/django-asgi-realtime/)**. Python 3.12+ and Django 6.1+. No Channels and no Redis: the WebSocket route goes in `urls.py` and `runserver` serves it.
- **Option B: Django Channels**. Python 3.10+ and Django 4.2+, with Redis for the channel layer.

## Prerequisites

- Python 3.12+ and Django 6.1+ (Option A), or Python 3.10+ and Django 4.2+ (Option B)
- Option B: a Redis server running

## Step 1: Installation

### Option A: django-asgi-realtime

```bash
pip install "django-liveview[realtime]" "django-asgi-realtime[server]"
```

The `server` extra installs Uvicorn, which `runserver` uses to serve WebSockets.

### Option B: Django Channels

```bash
pip install "django-liveview[channels]" daphne
```

The `channels` extra installs `channels` and `channels-redis`.

## Step 2: Configure Django Settings

### Option A: django-asgi-realtime

```python
# settings.py
INSTALLED_APPS = [
    "django_asgi_realtime",  # Before django.contrib.staticfiles, for runserver
    "liveview",
    # Your Django apps
    "django.contrib.admin",
    "django.contrib.auth",
    # ... rest of your apps
]

ASGI_APPLICATION = "your_project.asgi.application"

# send(None, data, broadcast=True) publishes through django-asgi-realtime
LIVEVIEW_TRANSPORT = "realtime"
```

Messages between connections travel in memory by default, which is enough for development and a single process. With several processes, set `PUBSUB` to a backend that crosses them (SQLite, PostgreSQL, the database or Redis):

```python
# settings.py
PUBSUB = {
    "default": {
        "BACKEND": "django_asgi_realtime.pubsub.backends.redis.RedisPubSub",
        "LOCATION": "redis://127.0.0.1:6379/0",
    }
}
```

### Option B: Django Channels

```python
# settings.py
INSTALLED_APPS = [
    "daphne",  # IMPORTANT: Must be FIRST for ASGI support
    "channels",
    "liveview",
    # Your Django apps
    "django.contrib.admin",
    "django.contrib.auth",
    # ... rest of your apps
]

# Set ASGI as the application interface
ASGI_APPLICATION = "your_project.asgi.application"

# Configure Redis as the channel layer
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [("127.0.0.1", 6379)],
            # Or use environment variable:
            # "hosts": [os.environ.get("REDIS_URL", "redis://127.0.0.1:6379")],
        },
    },
}
```

## Step 3: Configure ASGI Routing

### Option A: django-asgi-realtime

```python
# your_project/asgi.py
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "your_project.settings")

from django_asgi_realtime.asgi import get_asgi_application  # noqa: E402

application = get_asgi_application()
```

Add the WebSocket route to your root `urls.py`. It goes through your `MIDDLEWARE`, so `consumer.scope["user"]` and `consumer.scope["session"]` work as usual (every middleware must be async-capable, as Django's own are):

```python
# your_project/urls.py
from django.contrib import admin
from django.urls import include, path
from liveview.realtime import liveview_path

urlpatterns = [
    liveview_path(),  # ws/liveview/<str:room_name>/
    path("admin/", admin.site.urls),
    path("", include("your_app.urls")),
]
```

### Option B: Django Channels

Create or update your `asgi.py` file:

```python
# your_project/asgi.py
import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from channels.security.websocket import AllowedHostsOriginValidator
from liveview.routing import get_liveview_urlpatterns

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "your_project.settings")

# Initialize Django ASGI application early
django_asgi_app = get_asgi_application()

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter(get_liveview_urlpatterns()))
        ),
    }
)
```

## Step 4: Update Your Base Template

Add the required HTML attributes and JavaScript:

```html
<!-- templates/base.html -->
{% load static liveview %}
<!DOCTYPE html>
<html lang="en" data-room="{% liveview_room_uuid %}">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{% block title %}My Site{% endblock %}</title>
    {% block extra_head %}{% endblock %}
</head>
<body data-controller="page">
    {% block content %}{% endblock %}

    <!-- Django LiveView JavaScript (load at the end) -->
    <script src="{% static 'liveview/liveview.min.js' %}" defer></script>
    {% block extra_scripts %}{% endblock %}
</body>
</html>
```

**Important attributes:**
- `data-room` on `<html>`: identifier of the WebSocket room. `{% liveview_room_uuid %}` generates a random one, so rooms cannot be guessed (avoid predictable values such as user ids: anyone who knows a room name can connect to it). Each tab keeps the first room it receives (in `sessionStorage`) and reuses it until the tab is closed. If your HTML is cached (nginx, a CDN), leave `data-room` out: every visitor of a cached page would get the same room. Without it, the client generates a random one per tab.
- `data-controller="page"` on `<body>`: activates the Stimulus controller

## Step 5: Create Your First LiveView Component

### 5.1 Create the components directory

In any Django app, create a `liveview_components` directory:

```bash
mkdir your_app/liveview_components
touch your_app/liveview_components/__init__.py
```

### 5.2 Create a component

```python
# your_app/liveview_components/counter.py
from liveview import liveview_handler, send
from django.template.loader import render_to_string


@liveview_handler("increment_counter")
def increment_counter(consumer, content):
    """Increment counter and update the UI"""
    # Get the current value from the data-value attribute of the button
    current_value = int(content.get("data", {}).get("value", 0))

    # Increment
    new_value = current_value + 1

    # Render template with new value
    html = render_to_string("counter_display.html", {"value": new_value})

    # Send update to client
    send(consumer, {"target": "#counter-display", "html": html})


@liveview_handler("decrement_counter")
def decrement_counter(consumer, content):
    """Decrement counter and update the UI"""
    current_value = int(content.get("data", {}).get("value", 0))
    new_value = current_value - 1

    html = render_to_string("counter_display.html", {"value": new_value})

    send(consumer, {"target": "#counter-display", "html": html})
```

### 5.3 Create the templates

```html
<!-- templates/counter_display.html -->
<h2>Count: {{ value }}</h2>
<button
    data-liveview-function="decrement_counter"
    data-value="{{ value }}"
    data-action="click->page#run">
    -
</button>
<button
    data-liveview-function="increment_counter"
    data-value="{{ value }}"
    data-action="click->page#run">
    +
</button>
```

```html
<!-- templates/counter_page.html -->
{% extends "base.html" %}

{% block content %}
<div class="container">
    <h1>Counter Example</h1>
    <div id="counter-display">
        {% include "counter_display.html" with value=0 %}
    </div>
</div>
{% endblock %}
```

How it works:

- `data-action="click->page#run"` sends the click to the server, calling the handler named in `data-liveview-function`.
- Every other `data-*` attribute of the element arrives in `content["data"]`, with its name in snake_case: `data-value` becomes `content["data"]["value"]`.
- `send()` replaces the content of the `target` element (`#counter-display`) with the rendered HTML. That is why `counter_display.html` only contains the inside of the container.

### 5.4 Create a view

```python
# your_app/views.py
from django.shortcuts import render


def counter_view(request):
    return render(request, "counter_page.html")
```

### 5.5 Add URL

```python
# your_app/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path("counter/", views.counter_view, name="counter"),
]
```

## Step 6: Run Your Application

### Option A: django-asgi-realtime

```bash
# Development: runserver serves HTTP and WebSockets with Uvicorn
python manage.py runserver

# Production
uvicorn your_project.asgi:application --ws-per-message-deflate false
```

### Option B: Django Channels

```bash
# Start Redis (if not already running)
redis-server

# Development
python manage.py runserver

# Or explicitly use daphne
daphne -b 0.0.0.0 -p 8000 your_project.asgi:application
```

### Test it!

Visit http://localhost:8000/counter/ and click the +/- buttons. The counter should update in real-time without page reload!

## Step 7: Check Everything Works

### Verify WebSocket Connection

Open browser DevTools (F12) → Console. You should see:

```
Connecting to WebSockets server...
Connected to WebSockets server
```

### Verify Component Import

Check server console output. You should see:

```
✓ Imported: your_app.liveview_components.counter
```

## Troubleshooting

### WebSocket Connection Failed

**Problem:** `WebSocket connection to 'ws://localhost:8000/ws/liveview/...' failed`

**Solutions with django-asgi-realtime:**
1. Check that `liveview_path()` is in your root `urls.py`
2. Verify `django_asgi_realtime` is in `INSTALLED_APPS` before `django.contrib.staticfiles`, so `runserver` serves WebSockets
3. A 403 on the handshake means the `Origin` was refused: add it to `ALLOWED_HOSTS` or `CSRF_TRUSTED_ORIGINS`
4. If the server refuses to start naming a middleware, that middleware is sync-only: make it async-capable (`MiddlewareMixin`)

**Solutions with Django Channels:**
1. Make sure Redis is running: `redis-cli ping` should return `PONG`
2. Check `CHANNEL_LAYERS` configuration in settings.py
3. Verify `daphne` is first in `INSTALLED_APPS`
4. Make sure you're using `runserver` or `daphne` (not gunicorn/uwsgi)

**Both:** `ModuleNotFoundError` or an `ImportError` asking for an extra means no transport is installed: since 3.0, install `django-liveview[realtime]` or `django-liveview[channels]`.

### Components Not Imported

**Problem:** `Unknown function: my_function`

**Solutions:**
1. Check the file is inside a `liveview_components` directory of an app listed in `INSTALLED_APPS`
2. Verify the component file doesn't start with underscore (those are skipped)
3. Restart the server
4. Check server console for import errors (logged with their traceback)

### Room Not Defined

**Problem:** WebSocket URL contains `/ws/liveview/None/`

**Solution:** Ensure `data-room` attribute is set on `<html>` tag in your base template

## Next Steps

- [Frontend reference](FRONTEND.md): every `data-liveview-*` attribute and every key `send()` accepts
- [Browser history](BROWSER_HISTORY.md): back/forward support for SPA navigation
- [Full documentation](https://django-liveview.andros.dev/docs/install/)

## Need Help?

- GitHub Issues: https://github.com/Django-LiveView/liveview/issues
- Documentation: https://django-liveview.andros.dev/
