"""Allow/Block device buttons (Lane B).

Qt-dependent UI, but logic testable via qtbot offscreen.
Verifies deviceID capture from classifier, visibility, raw_lines append,
accumulation, and render integration.
"""

from __future__ import annotations

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PySide6.QtWidgets import QLabel

from uxplay_gui.classifier import classify
from uxplay_gui.rcfile import render
from uxplay_gui.ui.main_window import MainWindow


class _FakeSettings:
    def __init__(self, *args, **kwargs):
        self._store: dict[str, object] = {}

    def value(self, key: str, default=None):
        return self._store.get(key, default)

    def setValue(self, key: str, value: object) -> None:
        self._store[key] = value


@pytest.fixture
def fake_settings(monkeypatch: pytest.MonkeyPatch):
    fake = _FakeSettings()
    monkeypatch.setattr("uxplay_gui.ui.main_window.QSettings", lambda *a, **k: fake)
    return fake


def _patch_mainwindow_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stale_uxplay_pid", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_uxplay_bin", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stdbuf_bin", lambda: "/usr/bin/stdbuf")
    monkeypatch.setattr("uxplay_gui.ui.main_window.check_all", list)
    monkeypatch.setattr("uxplay_gui.ui.main_window.helpdoc.run_and_parse", lambda _: [])
    # Keep sink probe deterministic & fast — avoid real gst-inspect in UI tests.
    monkeypatch.setattr(
        "uxplay_gui.probe.installed_elements",
        lambda: {"waylandsink", "autovideosink", "pulsesink"},
    )
    monkeypatch.setattr(
        "uxplay_gui.ui.main_window.detect_session",
        lambda: type(
            "S",
            (),
            {
                "session_type": "generic",
                "desktops": frozenset(),
                "qt_qpa_platform": "",
                "wayland_display": "",
                "display": "",
                "has_display": True,
            },
        )(),
    )


def test_initial_device_area_hidden(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    # isHidden tracks explicit hide/show under offscreen
    assert window.device_area.isHidden() is True
    assert window._last_device_id is None
    assert window.allow_button.isEnabled() is True  # buttons exist but area hidden
    window.close()


def test_other_line_does_not_show_device_area(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    window._on_line("some future log line nobody has seen yet")
    assert window.device_area.isHidden() is True
    assert window._last_device_id is None
    window.close()


def test_client_connecting_shows_device_and_buttons(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    line = f"connection request from Roy's iPhone (iPhone15,2) with deviceID = {did}"
    window._on_line(line)
    assert window._last_device_id == did
    assert window.device_area.isHidden() is False
    # label shows device ID
    labels = window.device_area.findChildren(QLabel)
    combined = " ".join(lbl.text() for lbl in labels)
    assert did in combined
    # client label also updated
    assert "Roy's iPhone" in window.client_label.text()
    window.close()


def test_restrict_rejected_shows_device_area(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "11:22:33:44:55:66"
    line = f'client connections have been restricted to those with listed deviceID, use "-allow {did}" to allow this client to connect.'
    window._on_line(line)
    assert window._last_device_id == did
    assert window.device_area.isHidden() is False
    assert did in window.device_label.text()
    window.close()


def test_restrict_second_line_format(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "12:34:56:78:9A:BC"
    line = f'use "-allow {did}" to allow this client to connect.'
    window._on_line(line)
    assert window._last_device_id == did
    assert window.device_area.isHidden() is False
    window.close()


def test_blocked_rejected_shows_device_area(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:11"
    line = f"*** attempt to connect by blocked client (clientID {did}): DENIED"
    window._on_line(line)
    assert window._last_device_id == did
    assert window.device_area.isHidden() is False
    assert did in window.device_label.text()
    window.close()


def test_device_area_persists_after_disconnect(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    assert window.device_area.isHidden() is False
    window._on_line("Connection closed on socket 5")
    # still shows last device ID even though client disconnected
    assert window._last_device_id == did
    assert window.device_area.isHidden() is False
    assert did in window.device_label.text()
    assert window.client_label.text() == "No client connected."
    window.close()


def test_allow_click_appends_raw_line(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    # raw box initially empty
    assert window._advanced_page.raw_box.raw_lines() == ()
    window.allow_button.click()
    # should contain exactly one allow line
    lines = window._advanced_page.raw_box.raw_lines()
    assert f"allow {did}" in lines
    assert len([ln for ln in lines if ln.startswith("allow ")]) == 1
    # persisted via QSettings
    assert "allow" in str(fake_settings.value("raw_options", ""))
    window.close()


def test_block_click_appends_raw_line(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "11:22:33:44:55:66"
    window._on_line(f"*** attempt to connect by blocked client (clientID {did}): DENIED")
    window.block_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    assert f"block {did}" in lines
    window.close()


def test_multiple_clicks_accumulate_same_id(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    window.allow_button.click()
    window.allow_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    # two clicks -> two lines, even for same ID (MVP spec)
    assert lines.count(f"allow {did}") == 2
    window.close()


def test_multiple_device_ids_accumulate(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did1 = "AA:BB:CC:DD:EE:01"
    did2 = "AA:BB:CC:DD:EE:02"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did1}")
    window.allow_button.click()
    window._on_line(f"*** attempt to connect by blocked client (clientID {did2}): DENIED")
    window.block_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    assert f"allow {did1}" in lines
    assert f"block {did2}" in lines
    assert len(lines) == 2
    window.close()


def test_allow_then_block_both_present(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    window.allow_button.click()
    window.block_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    assert f"allow {did}" in lines
    assert f"block {did}" in lines
    window.close()


def test_raw_lines_included_in_render(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    did = "AA:BB:CC:DD:EE:FF"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    window.allow_button.click()
    options, raw_lines = window._build_rc_options()
    # raw_lines should contain the allow entry
    assert f"allow {did}" in raw_lines
    text = render(options, raw_lines)
    assert f"allow {did}" in text
    window.close()


def test_existing_raw_content_preserved_on_append(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    fake_settings.setValue("raw_options", "vs waylandsink")
    window = MainWindow()
    qtbot.addWidget(window)
    # pre-existing raw content loaded from QSettings
    assert "vs waylandsink" in window._advanced_page.raw_box.edit.toPlainText()
    did = "11:22:33:44:55:66"
    window._on_line(f"connection request from Foo (Bar) with deviceID = {did}")
    window.allow_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    assert lines[0] == "vs waylandsink"
    assert f"allow {did}" in lines
    window.close()


def test_click_without_device_id_does_nothing(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    assert window._last_device_id is None
    # direct click should be no-op (guarded)
    window.allow_button.click()
    window.block_button.click()
    assert window._advanced_page.raw_box.raw_lines() == ()
    window.close()


# Hypothesis: random MAC-like device IDs round-trip through classifier and UI
@given(st.from_regex(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}", fullmatch=True))
def test_hypothesis_device_id_capture_via_classifier(device_id: str) -> None:
    line = f"connection request from TestPhone (iPhone9,1) with deviceID = {device_id}"
    ev = classify(line)
    assert ev.device_id == device_id
    # also for blocked line
    blocked_line = f"*** attempt to connect by blocked client (clientID {device_id}): DENIED"
    ev2 = classify(blocked_line)
    assert ev2.device_id == device_id
    # restrict line
    restrict_line = f'use "-allow {device_id}" to allow this client to connect.'
    ev3 = classify(restrict_line)
    assert ev3.device_id == device_id


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(device_id=st.from_regex(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}", fullmatch=True))
def test_hypothesis_ui_allow_appends_arbitrary_id(  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings, device_id: str
) -> None:
    # qtbot/hypothesis interaction: hypothesis will call this function multiple times;
    # each invocation creates a new MainWindow (offscreen) and must clean up.
    # Clear persisted state between hypothesis examples (same fake_settings reused).
    fake_settings._store.clear()  # type: ignore[attr-defined]
    _patch_mainwindow_env(monkeypatch)
    window = MainWindow()
    qtbot.addWidget(window)
    line = f"connection request from HypoDevice (ModelX) with deviceID = {device_id}"
    window._on_line(line)
    assert window._last_device_id == device_id
    assert window.device_area.isHidden() is False
    window.allow_button.click()
    lines = window._advanced_page.raw_box.raw_lines()
    assert f"allow {device_id}" in lines
    # also block path
    window.block_button.click()
    lines2 = window._advanced_page.raw_box.raw_lines()
    assert f"block {device_id}" in lines2
    window.close()
