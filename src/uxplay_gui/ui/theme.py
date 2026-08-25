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
