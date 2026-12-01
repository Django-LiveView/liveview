"""Browser tests for the WebSocket connection: reconnection and rooms."""

import re

from conftest import WEBSOCKET_READY
from playwright.sync_api import Page, expect

ATTEMPT = re.compile(r"Attempting to reconnect \(attempt (\d+)\) in (\d+)ms")


def record_reconnect_attempts(page: Page):
    """Collect (attempt, delay in ms) from the reconnection log messages."""
    attempts = []

    def on_console(message):
        match = ATTEMPT.search(message.text)
        if match:
            attempts.append((int(match.group(1)), int(match.group(2))))

    page.on("console", on_console)
    return attempts


def break_connection(page: Page):
    """Point the client to a closed port and make the server drop the socket."""
    page.evaluate(
        """() => {
            window.realHost = window.webSocketConfig.host;
            window.webSocketConfig.host = '127.0.0.1:1';
            window.webSocketConfig.reconnectInterval = 200;
            window.webSocketConfig.reconnectMaxDelay = 600;
            window.myWebSocket.send(JSON.stringify({function: 'drop_connection'}));
        }"""
    )


def test_keeps_retrying_after_several_failed_attempts(open_page):
    # Given
    page = open_page("/")
    attempts = record_reconnect_attempts(page)
    break_connection(page)

    # When
    page.wait_for_timeout(3000)
    failed_attempts = len(attempts)
    page.evaluate("window.webSocketConfig.host = window.realHost")

    # Then
    assert failed_attempts >= 3
    page.wait_for_function(WEBSOCKET_READY, timeout=10000)
    expect(page.locator("#no-connection")).to_have_class("no-connection--hide")


def test_reconnection_delays_are_random(open_page):
    # Given
    page = open_page("/")
    attempts = record_reconnect_attempts(page)
    break_connection(page)

    # When
    page.wait_for_timeout(3000)
    page.evaluate("window.webSocketConfig.host = window.realHost")
    page.wait_for_function(WEBSOCKET_READY, timeout=10000)

    # Then: without jitter every delay would be exactly 200 * 1.5^n (capped)
    exponential = [max(250, min(600, round(200 * 1.5**n))) for n in range(20)]
    delays = [delay for _, delay in attempts]
    assert len(delays) >= 3
    assert delays != exponential[: len(delays)]
    assert all(250 <= delay <= 600 for delay in delays)


def test_each_tab_gets_its_own_room(open_page, page: Page):
    # Given
    first_tab = open_page("/")
    first_tab.evaluate("sessionStorage.setItem('room', 'first-tab-room')")
    first_tab.reload()
    first_tab.wait_for_function(WEBSOCKET_READY)

    # When
    second_tab = page.context.new_page()
    second_tab.goto("/")
    second_tab.wait_for_function(WEBSOCKET_READY)

    # Then
    assert first_tab.evaluate("sessionStorage.getItem('room')") == "first-tab-room"
    assert second_tab.evaluate("sessionStorage.getItem('room')") == "e2e-test-room"
    assert "first-tab-room" in first_tab.evaluate("window.myWebSocket.url")
    assert "e2e-test-room" in second_tab.evaluate("window.myWebSocket.url")
    second_tab.close()
