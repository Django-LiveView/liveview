"""Browser tests for attributes on the controller element and keyboard maps."""

import json

from conftest import WEBSOCKET_READY
from playwright.sync_api import Page, expect


def open_controls(page: Page):
    page.goto("/controls/")
    page.wait_for_function(WEBSOCKET_READY)
    return page


def last_echo(page: Page):
    return json.loads(page.locator("#echo").inner_text())


def press(page: Page, keys: str):
    """Clear the echo, press keys on the body and wait for the reply."""
    page.evaluate("document.querySelector('#echo').textContent = ''")
    page.keyboard.press(keys)
    expect(page.locator("#echo")).not_to_have_text("")
    return last_echo(page)


def test_init_on_the_controller_element_runs(page: Page):
    # When
    open_controls(page)

    # Then
    expect(page.locator("#echo")).to_contain_text('"label": "init"')


def test_keyboard_map_on_the_controller_element_works(page: Page):
    # Given
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")

    # When
    received = press(page, "w")

    # Then
    assert received["function"] == "echo_key"


def test_ctrl_shift_letter_can_be_mapped(page: Page):
    # Given
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")

    # When
    received = press(page, "Control+Shift+KeyP")

    # Then
    assert received["function"] == "echo_key"


def test_shift_letter_still_matches_the_letter_alone(page: Page):
    # Given
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")

    # When
    received = press(page, "Shift+KeyW")

    # Then
    assert received["function"] == "echo_key"


def test_shifted_symbol_keeps_its_name(page: Page):
    # Given
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")

    # When
    received = press(page, "Shift+Digit1")

    # Then
    assert received["function"] == "echo_key"


def test_alt_letter_matches_the_physical_key(page: Page):
    # Given: on macOS alt+f types "ƒ"
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")
    page.evaluate("document.querySelector('#echo').textContent = ''")

    # When
    page.evaluate(
        """() => document.body.dispatchEvent(new KeyboardEvent('keydown', {
            key: 'ƒ', code: 'KeyF', altKey: true, bubbles: true}))"""
    )

    # Then
    expect(page.locator("#echo")).to_contain_text('"function": "echo_key"')


def test_intersect_handlers_receive_only_the_element_data(page: Page):
    # Given
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")

    # When
    page.locator("#sentinel").scroll_into_view_if_needed()

    # Then
    expect(page.locator("#echo")).to_contain_text('"label": "data"')
    assert last_echo(page)["data"] == {"mode": "scroll"}


def test_messages_are_dispatched_on_document_after_a_reconnection(page: Page):
    # Given: a listener on document, then the server drops the WebSocket
    open_controls(page)
    expect(page.locator("#echo")).to_contain_text("init")
    page.evaluate(
        """() => {
            window.received = [];
            document.addEventListener('liveview:message',
                (event) => window.received.push(event.detail));
            window.firstWebSocket = window.myWebSocket;
            window.webSocketConfig.reconnectInterval = 200;
            window.myWebSocket.send(JSON.stringify({function: 'drop_connection'}));
        }"""
    )
    page.wait_for_function(
        "window.myWebSocket !== window.firstWebSocket"
        " && window.myWebSocket.readyState === 1",
        timeout=10000,
    )

    # When
    page.keyboard.press("w")

    # Then
    page.wait_for_function("window.received.length > 0")
    assert page.evaluate("window.received[0].target") == "#echo"
