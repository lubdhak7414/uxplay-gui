"""Tests for uxplay_gui.classifier.

Lines are copied verbatim from uxplay.cpp (see comments) so a wording
change upstream shows up here rather than silently breaking detection.
"""

from __future__ import annotations

from uxplay_gui.classifier import EventKind, ServerState, classify, fold


def test_version_line() -> None:
    # uxplay.cpp:2997
    line = "UxPlay 1.73.6: An Open-Source AirPlay mirroring server"
    assert classify(line).kind is EventKind.VERSION


def test_initialized_triggers_running() -> None:
    # lib/httpd.c:694
    event = classify("Initialized server socket(s)")
    assert event.kind is EventKind.INITIALIZED
    assert fold(ServerState.STARTING, event) is ServerState.RUNNING


def test_pin_announcement_captures_pin() -> None:
    # lib/raop_handlers.h:273
    line = '*** CLIENT MUST NOW ENTER PIN = "1234" AS AIRPLAY PASSWORD'
    event = classify(line)
    assert event.kind is EventKind.PIN_ANNOUNCED
    assert event.pin == "1234"


def test_connection_request_captures_client() -> None:
    # uxplay.cpp:2282
    line = (
        'connection request from Roy\'s iPhone (iPhone15,2) '
        "with deviceID = AA:BB:CC:DD:EE:FF"
    )
    event = classify(line)
    assert event.kind is EventKind.CLIENT_CONNECTED
    assert event.client == "Roy's iPhone (iPhone15,2)"


def test_connection_closed() -> None:
    # lib/httpd.c:238
    assert classify("Connection closed on socket 5").kind is EventKind.CLIENT_DISCONNECTED


def test_stopping_triggers_stopping_state() -> None:
    # uxplay.cpp:3309
    event = classify("Stopping RAOP Server...")
    assert event.kind is EventKind.STOPPING
    assert fold(ServerState.RUNNING, event) is ServerState.STOPPING


def test_unknown_option_is_fatal() -> None:
    # uxplay.cpp:1756, stderr
    line = 'unknown option -vdec, stopping (for help use option "-h")'
    event = classify(line)
    assert event.kind is EventKind.UNKNOWN_OPTION
    assert event.flag == "-vdec"
    assert fold(ServerState.STARTING, event) is ServerState.FAILED


def test_unrelated_line_is_other_and_does_not_change_state() -> None:
    event = classify("some future log line nobody has seen yet")
    assert event.kind is EventKind.OTHER
    assert fold(ServerState.RUNNING, event) is ServerState.RUNNING


def test_full_session_reaches_running_then_stopping() -> None:
    lines = [
        "UxPlay 1.73.6: An Open-Source AirPlay mirroring server",
        "Initialized server socket(s)",
        "Stopping RAOP Server...",
    ]
    state = ServerState.STARTING
    for line in lines:
        state = fold(state, classify(line))
    assert state is ServerState.STOPPING
