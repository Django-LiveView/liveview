# Changelog

All notable changes to Django LiveView will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.1] - 2026-12-14

### Added
- `liveview:message` event on `document` for every message received, after its HTML is rendered (`event.detail` is the data sent by the handler). Unlike listeners on `window.myWebSocket`, it survives reconnections

### Fixed
- `data-liveview-keyboard-map`, `data-liveview-init`, `data-liveview-focus` and the intersect attributes were ignored on the controller element itself (`<body data-controller="page" ...>`): only its descendants were looked up
- Keyboard maps: `shift` was dropped for letters and digits, so `ctrl+shift+p` could never be mapped. Now `shift+<letter>` matches first and falls back to the letter alone, so existing maps keep working
- Keyboard maps: with a modifier, letters and digits match the physical key when the browser reports another character, so `alt+f` works on macOS (where it types `ƒ`)
- Intersect handlers received the internal markers `intersection_observed` and `intersection_threshold_used` in `content["data"]`
- The `channels` extra installs `redis<8`: redis-py 8 sets a 5 second socket timeout, and channels-redis 4.3 consumers crashed with `TimeoutError` after a few idle seconds
- The `realtime` extra installs django-asgi-realtime with its `server` extra (Uvicorn): without it, `runserver` printed "Uvicorn is not installed: websockets are disabled"

## [3.0.0] - 2026-12-14

Django LiveView can now run without Channels, on [django-asgi-realtime](https://pypi.org/project/django-asgi-realtime/), and Channels is no longer a required dependency. Handlers, templates and the JavaScript client do not change. This release gathers the three release candidates below.

### Upgrading from 2.x
- Install the `channels` extra to keep everything as it was: `pip install "django-liveview[channels]"`. It installs the same packages 2.x did (`channels` and `channels-redis`); settings, `asgi.py` and handlers stay the same
- To move to django-asgi-realtime, see https://django-liveview.andros.dev/docs/install/

### Added
- `liveview.realtime`, the transport on django-asgi-realtime (extra `realtime`, Python 3.12+ and Django 6.1+): `RealtimeLiveViewConsumer`, `liveview_path()` for `urls.py`, and `broadcast()`, `send_to_room()`, `send_to_user()`, `publish_to_group()` and `apublish_to_group()` to send from any thread or process
- `LIVEVIEW_TRANSPORT` and `LIVEVIEW_PUBSUB` settings
- Python 3.13 classifier

### Changed
- **Breaking:** Channels is an optional dependency (extra `channels`). A plain `pip install django-liveview` installs no transport
- The transport is no longer labelled experimental
- The `realtime` extra only applies on Python 3.12+ (environment marker), so projects and lock files that also support older Python versions resolve (`uv sync --extra dev` failed on the release candidates). The `dev` extra installs django-asgi-realtime too, and its tests are skipped where it is not installed

### Fixed
- The 3.0.0rc1 entry listed async versions of `broadcast()`, `send_to_room()` and `send_to_user()` that do not exist: from async code, use `await apublish_to_group()`

## [3.0.0rc3] - 2026-12-13

Release candidate, not meant for production yet: install it explicitly with
`pip install "django-liveview[realtime]==3.0.0rc3"`.

### Fixed
- `liveview.realtime`: a reply sent after the client closed the socket (django-asgi-realtime's `WebSocketDisconnect`) is dropped and logged at `debug` level, as with Uvicorn and websockets, instead of logging the handler as failed with a traceback

## [3.0.0rc2] - 2026-12-13

Release candidate, not meant for production yet: install it explicitly with
`pip install "django-liveview[realtime]==3.0.0rc2"` (a plain `pip install django-liveview`
keeps installing 2.x).

### Changed
- **Breaking:** Channels is no longer a required dependency. Pick a transport with an extra: `django-liveview[channels]` (Channels and channels-redis, what 2.x installed) or `django-liveview[realtime]` (django-asgi-realtime, no Channels at all)
- `liveview`, `liveview.connections`, `liveview.decorators`, `liveview.realtime` and the template tags import without Channels installed. `liveview.consumers` and `liveview.routing` still need it, and say which extra to install when it is missing
- Helpers shared by both transports (`camel_to_snake`, `convert_keys_to_snake_case`, `resolve_broadcast_group`...) moved to `liveview.protocol`. They are still importable from `liveview.consumers`

## [3.0.0rc1] - 2026-12-13

Release candidate, not meant for production yet: install it explicitly with
`pip install "django-liveview==3.0.0rc1"` (a plain `pip install django-liveview`
keeps installing 2.x).

### Added
- Experimental transport on [django-asgi-realtime](https://pypi.org/project/django-asgi-realtime/), without Channels: `liveview.realtime`. Optional extra `realtime` (`pip install "django-liveview[realtime]==3.0.0rc1"`), which needs Python 3.12+ and Django 6.1+
- `RealtimeLiveViewConsumer`: served from `urls.py` with `liveview_path()`, through Django's middleware, session and authentication. Handlers do not change and keep running synchronously. LiveView groups (room, broadcast and a new per-user group) become pub/sub topics, so a broadcast is encoded once per process instead of once per consumer
- `broadcast()`, `send_to_room()` and `send_to_user()` (and their async versions) send from any thread or process: threads started by a handler, task workers and management commands, with no channel layer

### Changed
- With `LIVEVIEW_TRANSPORT = "realtime"`, `send(None, data, broadcast=True)` publishes through django-asgi-realtime instead of the Channels layer. Without the setting nothing changes

## [2.6.3] - 2026-12-02

### Fixed
- `send()` to a client that already closed the socket no longer raises: the message is dropped and logged at `debug` level. A thread started by a handler (for example, a notification removed after a few seconds) used to end with `Exception in thread` and a traceback when the visitor had left in the meantime
- Errors raised by a coroutine run through `call_from_thread()` no longer carry a misleading `RuntimeError: no running event loop` in their traceback

### Documentation
- `data-room` and `{% liveview_room_uuid %}`: pages served from a cache (nginx, a CDN) should leave `data-room` out, or every visitor of the cached page shares one room. The client then generates a random room per tab. The quickstart also said the room was kept in `localStorage`; since 2.6.0 it is kept per tab in `sessionStorage`

## [2.6.2] - 2026-12-01

### Fixed
- `AsyncLiveViewConsumer`: messages sent from a thread started by a handler (for example, a notification removed after a few seconds) were queued on another event loop and reached the browser late, sometimes several seconds later, or only when something else woke the connection up. The consumer now remembers its event loop and `send()`, `send_to_group()` and `broadcast_to_all()` run there from any thread
- `call_from_thread(consumer, func, *args)` in `liveview.connections` runs a coroutine function of an async consumer from synchronous code

## [2.6.1] - 2026-12-01

### Fixed
- A client that closes the tab or navigates away while its message is being handled is no longer logged as a handler error with a traceback (seen in production after 2.6.0: `uvicorn.protocols.utils.ClientDisconnected` / `websockets.exceptions.ConnectionClosedOK`). The reply has nobody to go to, so it is logged at `debug` level, and the registry no longer tries to send the error message through the closed socket
- `is_client_disconnected(error)` in `liveview.connections` tells these errors apart, checking the whole exception chain and without depending on the ASGI server

## [2.6.0] - 2026-12-01

Scaling release, based on load tests of Django Channels from 500 to 10,000 concurrent WebSockets (https://git.andros.dev/andros/django-channels-scaling-lab).

### Added
- `AsyncLiveViewConsumer`: asynchronous consumer with the same handler API. Handlers stay synchronous (they can use the ORM) and run in a worker thread, while replies and broadcasts are delivered on the event loop. In the load tests, a broadcast to 5,000 clients went from 1,027 ms to 245 ms (median) and used a third less CPU per message. Enable it with `LIVEVIEW_ASYNC_CONSUMER = True` or `get_liveview_path(consumer=AsyncLiveViewConsumer)`
- `LIVEVIEW_BROADCAST_GROUP` setting to rename the group every connection joins, or `None` to disable it (saves a `group_add` and a `group_discard` per connection when you never broadcast to everyone)
- `get_liveview_path()` accepts a `consumer` argument
- `window.webSocketConfig.reconnectInterval` and `reconnectMaxDelay` to tune the reconnection backoff
- The client reconnects immediately when the network comes back or the tab becomes visible again
- `getRoom()` exported by the client
- Options set in `window.webSocketConfig` before the script loads are merged with the defaults (before, defining the object replaced them, so setting one option dropped the default host and protocol)

### Changed
- Broadcasts are serialized once when sent, instead of once per receiving consumer. The channel layer event is now `{"type": "broadcast_message", "text": "<json>"}`; events built by hand with a `"message"` dict are still accepted
- Reconnection delays use exponential backoff with full jitter, so the clients dropped by a deploy or a restart no longer come back all at the same moment
- The client never gives up reconnecting (before, it stopped after 5 attempts and asked to reload the page); the delay grows up to 30 seconds and stays there
- The reconnection backoff only resets after the connection has been open for 5 seconds, so a server that accepts and drops connections does not cause an instant retry loop
- The room is stored in `sessionStorage`, so every tab gets its own room. It is still copied to `localStorage` for code that reads it from there, but that copy is deprecated: use `getRoom()` or `sessionStorage`
- camelCase to snake_case key conversion uses precompiled regular expressions and a cache

### Fixed
- The client stopped reconnecting after the first failed attempt: a second connection loss found the reconnection flag still set and never scheduled another try, leaving the page disconnected until reloaded
- An exception in a handler closed the WebSocket (code 1011) and forced the client to reconnect. The client still receives the error message, and the connection now stays open

## [2.5.0] - 2026-10-06

### Added
- `data-liveview-permanent`: elements that the navigation history never snapshots nor restores, for live widgets (presence counters, chats, notification areas) that were rolled back to stale values on back/forward. Inside a restored region, the live node (matched by `id`) is kept
- `data-liveview-replay="false"` on a `<script>`: it runs when the HTML arrives but not again on back/forward

### Fixed
- Navigation history: form values (text, checkboxes, radios, selects, textareas) were lost on back/forward because snapshots only keep attributes. They are now restored; password and file fields are never stored
- Navigation history: restoring an entry (back/forward) did not run its inline scripts, so any state they set outside the region (body classes, active menu links...) kept the values of the page you left, and the event listeners they added were lost. Restored regions now run their scripts again, once each and bound to their own region (`el`), after calling `el.__cleanup()`
- Inline scripts are no longer removed from the HTML inserted by `renderHTML`, so the DOM matches a server render and history snapshots include them. They are still executed only once per render (inserting HTML never runs them)
- Leading `<script>` tags of an HTML fragment were moved out of it by `DOMParser`; fragments are now parsed with a `<template>`

## [2.4.0] - 2026-10-06

### Added
- **Typing support**: the package now ships a `py.typed` marker (PEP 561), so type checkers use its annotations and projects running strict mypy can use django-liveview without overrides (thanks to Timothy Zykov, #4)
- Type annotations for the public API: `liveview_handler` preserves the signature of the decorated function, and `get_liveview_path` / `get_liveview_urlpatterns` return `URLPattern` / `list[URLPattern]`
- Typing stubs (`django-stubs`, `types-channels`, `types-setuptools`) added to the `dev` extra
- **Test suite**: unit tests for the registry, middleware, consumer, broadcasting, routing, auto-discovery, template tags and typing (in-memory channel layer, no Redis needed), plus Playwright browser tests for the navigation history that run with Docker (`tests/e2e`)
- `pre-commit` hooks running `ruff check` and `ruff format`

### Changed
- `LiveviewHandlerRegistry.get_handler` is now annotated as returning `Callable | None`, matching its actual behaviour when the handler does not exist
- Errors while importing a `liveview_components` module are logged with their traceback (`logging`) instead of printed
- `ruff format` replaces `black` in the `dev` extra

### Fixed
- Navigation history: after the stored journal was lost (memory-only mode or cleared `sessionStorage`) and the page was reloaded, going back changed the URL but not the content; unknown entries now fall back to a full page reload
- `LiveViewConsumer.connect` created a `group_add` coroutine that was never awaited (`RuntimeWarning` on every connection)
- `send(None, data, broadcast=True)` raised `ValueError` even though broadcasting does not need a consumer; it now sends to the broadcast group, so you can broadcast from outside a handler (e.g. a background task)
- A missing channel layer (`CHANNEL_LAYERS`) when broadcasting is now reported explicitly
- `docs/QUICKSTART.md` used the old `django_liveview` package name and static path
- `setup.py` `dev` extra was out of sync with `pyproject.toml`, and its URL pointed to the old repository

## [2.3.0] - 2026-06-03

### Added
- **Browser history support**: back and forward buttons now restore the page state. Before any DOM region is overwritten or removed, its previous state is recorded in an ordered journal (sessionStorage, per tab), and `popstate` replays the exact inverse (or direct) process
- Snapshots include metadata per history entry: URL, title, `lang` attribute and scroll position
- Multi-step jumps (`history.go(-3)`), zigzag navigation (back/forward/back) and history branching (navigating after going back discards forward entries, like native browser history)
- Intra-page state (counters, removed elements, appended lists) is restored "as you left it", with baselines for entries older than the first mutation of a region
- Graceful fallbacks: full page reload when an entry is unknown or pruned, memory-only mode when the storage quota is exceeded
- New `liveview:history-restored` event dispatched on `document` after each restore

### Changed
- `renderHTML` no longer calls `history.pushState` directly; URL updates are handled by the new history module, which tags every entry with its index

## [2.2.0] - 2026-02-17

### Added
- **Script cleanup**: `el.__cleanup()` is called automatically before replacing or removing an element, allowing scripts to release timers, observers, and third-party library instances (e.g. `chart.destroy()`)
- **Script local context**: inline `<script>` tags in HTML responses now receive `el` and `this` bound to the target element, removing the need for global DOM selectors

### Changed
- Script extraction now uses DOMParser instead of regex, handling edge cases such as template literals containing `</script>`
- Scripts with a non-executable `type` attribute (e.g. `text/template`) are no longer extracted or executed

## [2.1.9] - 2026-01-07

### Added
- **Keyboard Events Support**: New `data-liveview-keyboard-map` attribute for declarative keyboard shortcut handling
- Support for letter keys (a-z), number keys (0-9), and special keys (esc, enter, space, tab, arrows, etc.)
- Support for modifier keys: ctrl, alt, meta (Command/Windows), shift
- Support for key combinations like ctrl+s, alt+f, meta+k, ctrl+shift+p
- Automatic focus management for keyboard-enabled elements
- Dynamic element support via MutationObserver for keyboard maps
- Proper cleanup of keyboard event listeners on disconnect
- Scoped keyboard shortcuts (global on body or local on specific elements)

### Changed
- Updated rollup configuration to output to liveview/static directory
- Improved frontend controller with keyboard event normalization

## [2.1.4] - 2025-12-06

### Added
- **Auto-generated UUID room IDs**: If no `data-room` attribute is specified in the HTML, the framework now automatically generates a cryptographically random UUID for each user
- UUID generation uses native `crypto.randomUUID()` API when available (HTTPS), with fallback polyfill for older browsers or HTTP contexts
- Room IDs are now persisted in localStorage across page reloads

### Changed
- **Security Improvement**: Default behavior now uses random UUIDs instead of requiring manual room ID configuration
- Updated documentation with comprehensive security best practices section
- `data-room` attribute is now optional - recommended to omit for automatic UUID generation

### Security
- **CRITICAL**: Addressed potential IDOR (Insecure Direct Object Reference) vulnerability when using predictable room IDs like user IDs
- Documentation now includes warnings about security risks of predictable room IDs
- Added security best practices guide explaining room ID security implications

## [2.0.0] - 2025-11-20

### Changed
- **BREAKING:** Module name changed from `django_liveview` to `liveview` for cleaner imports
- **BREAKING:** Import paths changed from `from django_liveview` to `from liveview`
- **BREAKING:** INSTALLED_APPS now uses `"liveview"` instead of `"django_liveview"`
- **BREAKING:** Static files path changed from `static/django_liveview/` to `static/liveview/`
- Improved routing with `get_liveview_urlpatterns()` helper function
- JavaScript assets now bundled within the package
- Complete package restructure for distribution via pip/PyPI
- Comprehensive documentation with 13+ feature examples

### Note
- Package name on PyPI remains `django-liveview`
- This provides cleaner imports: `from liveview import liveview_handler, send`

### Added
- Professional package structure with pyproject.toml
- Comprehensive documentation (README, QUICKSTART, MIGRATION_GUIDE)
- Git repository with semantic versioning
- Static assets included in package

### Migration Guide
See MIGRATION_GUIDE.md for detailed migration instructions from v0.1.0

## [0.1.0] - 2025-11-12

### Added
- Initial release of Django LiveView
- Core decorator-based handler system (`@liveview_handler`)
- WebSocket consumer with auto-discovery of components
- JavaScript client with automatic reconnection
- Stimulus controller for page interactions
- Intersection Observer support for infinite scroll and lazy loading
- Auto-focus functionality for dynamic elements
- Init functions for component initialization
- Broadcast support for multi-user updates
- Multi-language support (i18n)
- Form data extraction and validation
- Custom data attributes support
- Middleware system for handlers
- Type hints throughout the codebase
- Comprehensive documentation and examples
- Bundled JavaScript assets (minified and source)
- Python package configuration (pyproject.toml, setup.py)
- Test configuration
- MIT License

### Features
- Real-time bidirectional communication via WebSockets
- Server-side rendering with Python/Django
- No heavy JavaScript framework required
- Automatic camelCase ↔ snake_case conversion
- Exponential backoff reconnection strategy
- Message queuing during disconnection
- Network status detection
- Browser history management
- Scroll management (smooth scroll, scroll to top)
- Dynamic HTML updates (replace, append, remove)
- Custom routing configuration support

[2.0.0]: https://github.com/tanrax/django-liveview/releases/tag/v2.0.0
[0.1.0]: https://github.com/tanrax/django-liveview/releases/tag/v0.1.0
