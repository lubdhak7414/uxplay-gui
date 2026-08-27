"""Hyprland hint UI tests (SPEC.md §3.7)."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QLabel

from uxplay_gui.option_model import (
    OptionModel,  # noqa: F401  # imported for side-effects in other branches
)
from uxplay_gui.ui.main_window import MainWindow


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
    # Patch the QSettings class used by MainWindow
    monkeypatch.setattr("uxplay_gui.ui.main_window.QSettings", lambda *a, **k: fake)
    # Also patch diagnostics etc? Not needed
    return fake


def _patch_mainwindow_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Avoid dialogs and external probes during MainWindow construction
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stale_uxplay_pid", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_uxplay_bin", lambda: None)
    monkeypatch.setattr("uxplay_gui.ui.main_window.find_stdbuf_bin", lambda: "/usr/bin/stdbuf")
    monkeypatch.setattr("uxplay_gui.ui.main_window.check_all", list)
    # Avoid helpdoc cache probing real binary
    monkeypatch.setattr("uxplay_gui.ui.main_window.helpdoc.run_and_parse", lambda _: [])


def test_hyprland_hint_shown_when_hyprland(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    # ensure not dismissed
    fake_settings.setValue("hyprland_hint_dismissed", False)
    window = MainWindow()
    qtbot.addWidget(window)
    # isHidden tracks explicit hide/show under offscreen (see advanced_page tests)
    assert window.hyprland_hint_box.isHidden() is False
    # contains copyable rule and hyprctl note
    labels = window.hyprland_hint_box.findChildren(QLabel)
    combined = " ".join(lbl.text() for lbl in labels)
    assert "windowrulev2" in combined
    assert "hyprctl clients" in combined
    window.close()


def test_hyprland_hint_hidden_when_not_hyprland(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    fake_settings.setValue("hyprland_hint_dismissed", False)
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.hyprland_hint_box.isHidden() is True
    window.close()


def test_hyprland_hint_hidden_when_dismissed(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    fake_settings.setValue("hyprland_hint_dismissed", True)
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.hyprland_hint_box.isHidden() is True
    window.close()


def test_hyprland_hint_dismiss_persists_via_qsettings(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    fake_settings.setValue("hyprland_hint_dismissed", False)
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.hyprland_hint_box.isHidden() is False
    # simulate dismiss click
    window._on_dismiss_hyprland_hint()
    assert window.hyprland_hint_box.isHidden() is True
    assert fake_settings.value("hyprland_hint_dismissed") is True
    window.close()


def test_hyprland_detection_colon_separated(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:Hyprland")
    fake_settings.setValue("hyprland_hint_dismissed", False)
    window = MainWindow()
    qtbot.addWidget(window)
    assert window.hyprland_hint_box.isHidden() is False
    window.close()


def test_hyprland_hint_never_writes_hyprland_conf(
    monkeypatch: pytest.MonkeyPatch, qtbot, fake_settings: _FakeSettings
) -> None:  # type: ignore[no-untyped-def]
    """Information only — code path must never touch hyprland.conf."""

    _patch_mainwindow_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    fake_settings.setValue("hyprland_hint_dismissed", False)
    # Spy on open/write to hyprland.conf
    opened = []

    orig_open = open

    def spy_open(path, *a, **kw):  # type: ignore[no-untyped-def]
        if "hyprland" in str(path).lower():
            opened.append(str(path))
        return orig_open(path, *a, **kw)

    monkeypatch.setattr("builtins.open", spy_open)
    window = MainWindow()
    qtbot.addWidget(window)
    # dismiss should only touch QSettings, not filesystem
    window._on_dismiss_hyprland_hint()
    assert not opened
    window.close()
