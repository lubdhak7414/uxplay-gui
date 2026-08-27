"""Dark/light detection (SPEC §3.10, PLAN §1.3).

is_dark() uses QStyleHints.colorScheme() when known, falling back to
QPalette.Window luminance. This suite mocks the hints and palette.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

from uxplay_gui.ui import theme
from uxplay_gui.ui.status_dot import StatusDot


class _FakeHints:
    def __init__(self, scheme: Qt.ColorScheme):
        self._scheme = scheme

    def colorScheme(self) -> Qt.ColorScheme:  # type: ignore[no-untyped-def]
        return self._scheme


def _set_app_palette_window(color: QColor) -> None:
    app = QApplication.instance()
    assert app is not None
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, color)
    app.setPalette(pal)


def test_is_dark_with_color_scheme_dark(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Dark))
    assert theme.is_dark() is True


def test_is_dark_with_color_scheme_light(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Light))
    assert theme.is_dark() is False


def test_is_dark_unknown_falls_back_to_light_palette(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Unknown))
    # Luminance 255 => light
    _set_app_palette_window(QColor(255, 255, 255))
    assert theme.is_dark() is False
    # Another light: 200,200,200
    _set_app_palette_window(QColor(200, 200, 200))
    assert theme.is_dark() is False


def test_is_dark_unknown_falls_back_to_dark_palette(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Unknown))
    _set_app_palette_window(QColor(0, 0, 0))
    assert theme.is_dark() is True
    _set_app_palette_window(QColor(30, 30, 30))
    assert theme.is_dark() is True
    # 60,60,60 luminance 60 <128 => dark
    _set_app_palette_window(QColor(60, 60, 60))
    assert theme.is_dark() is True


def test_is_dark_luminance_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Unknown))
    # luminance = 0.299*R+0.587*G+0.114*B ; due to float, 128 grey is 127.99 <128 => dark
    _set_app_palette_window(QColor(127, 127, 127))
    assert theme.is_dark() is True
    _set_app_palette_window(QColor(128, 128, 128))
    assert theme.is_dark() is True  # 127.999... <128
    # 129 => >128 => light
    _set_app_palette_window(QColor(129, 129, 129))
    assert theme.is_dark() is False


def test_is_dark_unknown_with_colored_palette(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(QGuiApplication, "styleHints", lambda: _FakeHints(Qt.ColorScheme.Unknown))
    # Pure red 255,0,0 => 0.299*255=76 <128 => dark (red is darkish)
    _set_app_palette_window(QColor(255, 0, 0))
    assert theme.is_dark() is True
    # Pure green 0,255,0 => 0.587*255=149 >=128 => light
    _set_app_palette_window(QColor(0, 255, 0))
    assert theme.is_dark() is False
    # Pure blue 0,0,255 => 0.114*255=29 <128 => dark
    _set_app_palette_window(QColor(0, 0, 255))
    assert theme.is_dark() is True


def test_has_platform_theme_true_when_themed(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtGui import QIcon

    monkeypatch.setattr(QIcon, "themeName", classmethod(lambda cls: "breeze-dark"))
    assert theme.has_platform_theme() is True
    assert theme.detect_platform_theme_after_app() is True


def test_has_platform_theme_false_when_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtGui import QIcon

    monkeypatch.setattr(QIcon, "themeName", classmethod(lambda cls: ""))
    assert theme.has_platform_theme() is False
    assert theme.detect_platform_theme_after_app() is False


def test_status_dot_uses_palette_not_hardcoded(qtbot) -> None:  # type: ignore[no-untyped-def]
    """StatusDot must derive from QPalette, not hardcoded green/red (SPEC §3.3)."""
    dot = StatusDot()
    qtbot.addWidget(dot)
    # Source must not contain hardcoded color literals
    from pathlib import Path

    text = (
        Path(__file__).parent.parent / "src" / "uxplay_gui" / "ui" / "status_dot.py"
    ).read_text()
    # No hex green/red literals outside comments? Check for typical hardcoded values
    assert "palette" in text.lower()
    # Should reference Highlight / Mid roles
    assert "Highlight" in text or "highlight" in text.lower()
    assert "Mid" in text or "mid" in text.lower()
    # No literal green hex
    assert "#00ff00" not in text.lower()
    assert "#ff0000" not in text.lower()


def test_status_dot_repaints_on_state_change(qtbot) -> None:  # type: ignore[no-untyped-def]
    from uxplay_gui.classifier import ServerState

    dot = StatusDot()
    qtbot.addWidget(dot)
    dot.set_state(ServerState.RUNNING)
    assert dot._state == ServerState.RUNNING  # type: ignore[attr-defined]
    dot.set_state(ServerState.STOPPED)
    assert dot._state == ServerState.STOPPED  # type: ignore[attr-defined]


def test_icons_init_fallback_called_without_error(qtbot) -> None:  # type: ignore[no-untyped-def]
    from uxplay_gui.ui.icons import init_icon_fallback

    # Should not raise; after call QIcon.fromTheme should resolve via fallback
    init_icon_fallback()

    # At least the helper never returns null via icon()
    from PySide6.QtWidgets import QStyle

    from uxplay_gui.ui.icons import icon

    ic = icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
    assert not ic.isNull()
