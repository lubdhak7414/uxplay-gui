"""MainWindow behaviour that does not need a running uxplay."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings

from uxplay_gui import paths
from uxplay_gui.classifier import ServerState
from uxplay_gui.ui.main_window import MainWindow


@pytest.fixture
def settings(tmp_path):
    for fmt in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):
        QSettings.setPath(fmt, QSettings.Scope.UserScope, str(tmp_path))
    s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
    assert s.fileName().startswith(str(tmp_path))
    s.setValue("wizard_done", True)
    s.sync()
    return s


def _window(qtbot) -> MainWindow:
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def test_expanded_log_is_remembered(qtbot, settings):
    settings.setValue("log_collapsed", "false")
    settings.sync()
    assert _window(qtbot)._log_collapsed is False


def test_over_long_saved_pin_is_dropped(qtbot, settings):
    settings.setValue("pin", "123456")
    settings.sync()
    assert _window(qtbot)._model.get("pin") == ""


def test_out_of_range_saved_port_is_clamped(qtbot, settings):
    settings.setValue("p", "65535")
    settings.sync()
    assert _window(qtbot)._model.get("p") == "65533"


def test_uxplay_stopping_by_itself_is_a_failure(qtbot, settings):
    window = _window(qtbot)
    window._set_state(ServerState.RUNNING)
    window._on_output("Stopping RAOP Server...")
    window._on_process_finished()
    assert window._state == ServerState.FAILED


def test_output_while_stopping_does_not_revive(qtbot, settings):
    window = _window(qtbot)
    window._set_state(ServerState.STOPPING)
    window._on_output("Initialized server socket(s)")
    window._on_process_finished()
    assert window._state == ServerState.STOPPED
