"""Dark/light detection that does not trust an absent platform theme.

PLAN.md S:1.3 — with no platform theme, `QStyleHints.colorScheme()` returns
Unknown. Fall back to the luminance of `QPalette.Window` rather than
guessing a fixed color.
"""

from __future__ import annotations

from typing import cast

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication


def has_platform_theme() -> bool:
    """Whether a QPlatformTheme is active (PLAN.md §1.4).

    Must be called *after* constructing ``QApplication``. Returns True
    iff ``QIcon.themeName() != ""`` (or equivalently the style is not
    the fallback ``"fusion"``). Do not use ``QT_QPA_PLATFORMTHEME`` for
    this — on a default KDE Plasma session that variable is unset yet
    the theme still resolves via ``XDG_CURRENT_DESKTOP``.
    """
    from PySide6.QtGui import QIcon

    return QIcon.themeName() != ""


def detect_platform_theme_after_app() -> bool:
    """Alias of :func:`has_platform_theme` for the name the Lane D spec uses."""
    return has_platform_theme()


def is_dark() -> bool:
    hints = QGuiApplication.styleHints()
    scheme = hints.colorScheme()
    if scheme != Qt.ColorScheme.Unknown:
        return scheme == Qt.ColorScheme.Dark
    app = cast(QApplication, QApplication.instance())
    assert app is not None
    window = app.palette().color(QPalette.ColorRole.Window)
    luminance = 0.299 * window.red() + 0.587 * window.green() + 0.114 * window.blue()
    return luminance < 128


def window_luminance() -> float:
    """Return Window palette luminance 0..255 (for testing the <128 gate)."""
    app = cast(QApplication, QApplication.instance())
    assert app is not None
    c = app.palette().color(QPalette.ColorRole.Window)
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()


def connect_theme_changed(slot: object) -> bool:
    """Connect *slot* to colorSchemeChanged if available; return whether connected."""
    try:
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(slot)  # type: ignore[attr-defined,unused-ignore]
            return True
    except Exception:  # noqa: BLE001, S110
        pass
    return False
