"""Lane E: tray opt-in enhancement (SPEC §3.6).

Must be strictly enhancement: when no host is available (offscreen)
no tray is ever created and the checkbox is hidden. When mocked
available, opt-in creates the tray, toggles setQuitOnLastWindowClosed,
and hide-on-close hides instead of quitting.
"""

from __future__ import annotations

import pytest
from PySide6.QtGui import QCloseEvent, QIcon
from PySide6.QtWidgets import QApplication, QStyle, QSystemTrayIcon

from uxplay_gui.ui.icons import icon
from uxplay_gui.ui.main_window import MainWindow
from uxplay_gui.ui.tray import create_tray, is_tray_available


class _FakeSettings:
    def __init__(self, *args, **kwargs):
        self._store: dict[str, object] = {}

    def value(self, key: str, default=None):  # type: ignore[no-untyped-def]
        return self._store.get(key, default)

    def setValue(self, key: str, value: object) -> None:
        self._store[key] = value


@pytest.fixture
def fake_settings(monkeypatch: pytest.MonkeyPatch):
    fake = _FakeSettings()
    monkeypatch.setattr("uxplay_gui.ui.main_window.QSettings", lambda *a, **k: fake)
    # also patch tray creation's settings read? Not needed, window passes its own
    return fake


def _patch_mainwindow_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stale_uxplay_pid", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_uxplay_bin", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stdbuf_bin", lambda: "/usr/bin/stdbuf")
    monkeypatch.setattr("uxplay_gui.ui.main_window.check_all", list)
    monkeypatch.setattr("uxplay_gui.ui.main_window.helpdoc.run_and_parse", lambda _: [])
    monkeypatch.setattr("uxplay_gui.ui.main_window.rc_import.find_existing_rc", lambda: None)
    # Keep onboarding deterministic
    monkeypatch.setattr("uxplay_gui.session.is_hyprland", lambda _s: False)


def test_tray_unavailable_hides_checkbox_and_no_tray(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)
    app = QApplication.instance()
    assert app is not None
    # Ensure default
    QApplication.instance().setQuitOnLastWindowClosed(True)  # type: ignore[attr-defined]
    fake_settings.setValue("tray_opt_in", False)

    window = MainWindow()
    qtbot.addWidget(window)

    # Only supported surface is the window; no tray ever created.
    assert window.tray_checkbox.isHidden() is True
    assert window._tray_controller is None
    assert is_tray_available() is False
    assert QApplication.instance().quitOnLastWindowClosed() is True  # type: ignore[attr-defined]
    window.close()


def test_tray_unavailable_ignores_opt_in_true(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)
    fake_settings.setValue("tray_opt_in", True)
    app = QApplication.instance()
    assert app is not None
    QApplication.instance().setQuitOnLastWindowClosed(True)  # type: ignore[attr-defined]

    window = MainWindow()
    qtbot.addWidget(window)

    # Even with opt_in stored True, no host → no tray and still quitting.
    assert window.tray_checkbox.isHidden() is True
    assert window._tray_controller is None
    assert QApplication.instance().quitOnLastWindowClosed() is True  # type: ignore[attr-defined]
    window.close()


def test_tray_available_opt_in_creates_tray_and_toggles_quit_flag(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", False)
    app = QApplication.instance()
    assert app is not None
    QApplication.instance().setQuitOnLastWindowClosed(True)  # type: ignore[attr-defined]

    window = MainWindow()
    qtbot.addWidget(window)

    assert window.tray_checkbox.isHidden() is False
    assert window._tray_controller is None
    assert QApplication.instance().quitOnLastWindowClosed() is True  # type: ignore[attr-defined]
    assert is_tray_available() is True

    # Opt-in → creates tray, flips quitOnLastWindowClosed
    window.tray_checkbox.setChecked(True)
    assert fake_settings.value("tray_opt_in") is True
    assert window._tray_controller is not None
    assert QApplication.instance().quitOnLastWindowClosed() is False  # type: ignore[attr-defined]
    # Icon must be non-null via fallback chain
    controller = window._tray_controller
    assert controller is not None
    # internal tray icon never null
    tray_icon = getattr(controller, "_tray", None)
    assert tray_icon is not None
    assert not tray_icon.icon().isNull()

    # Opt-out → destroys tray, restores flag
    window.tray_checkbox.setChecked(False)
    assert window._tray_controller is None
    assert QApplication.instance().quitOnLastWindowClosed() is True  # type: ignore[attr-defined]
    assert fake_settings.value("tray_opt_in") is False

    window.close()


def test_tray_controller_initial_opt_in_true(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)

    assert window.tray_checkbox.isChecked() is True
    assert window._tray_controller is not None
    assert QApplication.instance().quitOnLastWindowClosed() is False  # type: ignore[attr-defined]
    window.tray_checkbox.setChecked(False)
    window.close()


def test_hide_on_close_when_tray_opt_in(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)
    # Ensure controller exists and opt-in true
    assert window._tray_controller is not None
    assert QApplication.instance().quitOnLastWindowClosed() is False  # type: ignore[attr-defined]
    window.show()
    qtbot.waitExposed(window)

    event = QCloseEvent()
    window.closeEvent(event)
    # Tray opt-in + tray visible → ignore and hide, UxPlay keeps running
    assert not event.isAccepted()
    assert window.isHidden() is True

    # Cleanup: destroy tray so quit doesn't try to hide again
    if window._tray_controller is not None:
        window._tray_controller.destroy()  # type: ignore[attr-defined]
        window._tray_controller = None
    # Reset flag for next close
    QApplication.instance().setQuitOnLastWindowClosed(True)  # type: ignore[attr-defined]
    window.close()


def test_close_without_opt_in_accepts(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", False)

    window = MainWindow()
    qtbot.addWidget(window)
    assert window._tray_controller is None
    window.show()
    qtbot.waitExposed(window)

    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()

    window.close()


def test_tray_menu_has_at_most_three_entries(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)

    controller = window._tray_controller
    assert controller is not None
    tray = controller._tray
    assert tray is not None
    menu = tray.contextMenu()
    assert menu is not None
    actions = menu.actions()
    # At most 3 entries: Show, Start/Stop, Quit
    assert len(actions) <= 3
    assert len(actions) == 3
    texts = [a.text() for a in actions]
    assert "Show" in texts
    assert "Quit" in texts
    # One of Start or Stop must be present
    assert any(t in ("Start", "Stop") for t in texts)

    window.tray_checkbox.setChecked(False)
    window.close()


def test_tray_tooltip_updates_with_state(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)
    controller = window._tray_controller
    assert controller is not None
    tray = controller._tray
    assert tray is not None

    from uxplay_gui.classifier import ServerState

    controller.update_state(ServerState.STOPPED)  # type: ignore[attr-defined]
    assert "Stopped" in tray.toolTip()

    controller.update_state(ServerState.RUNNING, "No client connected.")  # type: ignore[attr-defined]
    # No client text is suppressed for default label
    assert "Running" in tray.toolTip()

    controller.update_state(ServerState.RUNNING, "iPhone (iPhone)")  # type: ignore[attr-defined]
    assert "Running" in tray.toolTip()
    assert "iPhone" in tray.toolTip()

    # Start/Stop action text follows state
    toggle = controller._toggle_action
    assert toggle is not None
    controller.update_state(ServerState.STOPPED)  # type: ignore[attr-defined]
    assert toggle.text() == "Start"
    controller.update_state(ServerState.RUNNING)  # type: ignore[attr-defined]
    assert toggle.text() == "Stop"

    window.tray_checkbox.setChecked(False)
    window.close()


def test_create_tray_helper_returns_none_when_unavailable(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: False)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)

    # Helper should also respect availability
    app = QApplication.instance()
    assert app is not None
    result = create_tray(window, app, fake_settings)  # type: ignore[arg-type]
    assert result is None

    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", False)
    result2 = create_tray(window, app, fake_settings)  # type: ignore[arg-type]
    assert result2 is None

    window.close()


def test_tray_icon_fallback_non_null(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    # Directly test the tray icon fallback chain never returns null,
    # and the generic icon() helper never returns null.
    _patch_mainwindow_env(monkeypatch)
    # Force fromTheme to return null by clearing fallback theme
    monkeypatch.setattr(QIcon, "fromTheme", lambda *a, **k: QIcon())
    # icon() should still return a non-null standard pixmap
    ic = icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
    assert not ic.isNull()
    ic2 = icon("uxplay-gui", QStyle.StandardPixmap.SP_ComputerIcon)
    assert not ic2.isNull()

    # Tray icon helper should also be non-null even when fromTheme is null
    from uxplay_gui.ui.tray import _tray_icon

    tray_ic = _tray_icon()
    assert not tray_ic.isNull()


def test_quit_from_tray_stops_and_quits(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    fake_settings.setValue("tray_opt_in", True)

    window = MainWindow()
    qtbot.addWidget(window)
    assert window._tray_controller is not None

    # Mock supervisor running and stop
    called = {"stop": False}

    class FakeSup:
        def is_running(self):  # type: ignore[no-untyped-def]
            return True

        def stop(self):  # type: ignore[no-untyped-def]
            called["stop"] = True

    window._supervisor = FakeSup()  # type: ignore[assignment]

    # Mock QMessageBox.question to Yes
    monkeypatch.setattr(
        "uxplay_gui.ui.main_window.QMessageBox.question",
        lambda *a, **k: (
            __import__("PySide6.QtWidgets", fromlist=["QMessageBox"]).QMessageBox.StandardButton.Yes
        ),
    )
    # Patch app.quit to capture
    app = QApplication.instance()
    assert app is not None
    quit_called = {"v": False}
    orig_quit = app.quit
    monkeypatch.setattr(app, "quit", lambda: quit_called.__setitem__("v", True))

    window._quit_from_tray()
    assert called["stop"] is True
    assert quit_called["v"] is True
    # tray should have been torn down
    assert window._tray_controller is None

    # restore
    monkeypatch.setattr(app, "quit", orig_quit)
    window.close()


def test_qt_free_modules_still_qt_free() -> None:
    from pathlib import Path

    for mod in (
        "helpdoc.py",
        "rcfile.py",
        "probe.py",
        "classifier.py",
        "firewall.py",
        "mdns.py",
        "session.py",
    ):
        text = (Path(__file__).parent.parent / "src" / "uxplay_gui" / mod).read_text()
        assert "from PySide6" not in text, mod
        assert "import PySide6" not in text, mod
        assert "from PyQt" not in text, mod
