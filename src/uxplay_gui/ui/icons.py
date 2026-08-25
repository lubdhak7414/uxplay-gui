"""Icon resolution that never renders an invisible button.

PLAN.md S:1.3 — with no platform theme (default GNOME, XFCE, Hyprland),
`QIcon.fromTheme` returns a null icon for every name. Setting a fallback
theme name fixes this everywhere without touching `QT_QPA_PLATFORMTHEME`.
"""

from __future__ import annotations

from typing import cast

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle


def init_icon_fallback() -> None:
    """Call once, after constructing QApplication."""
    QIcon.setFallbackThemeName("breeze")
    if QIcon.fromTheme("media-playback-start").isNull():
        QIcon.setFallbackThemeName("Adwaita")


def icon(name: str, fallback: QStyle.StandardPixmap) -> QIcon:
    """Resolve a themed icon, falling back to the style's built-in pixmap."""
    ic = QIcon.fromTheme(name)
    if not ic.isNull():
        return ic
    app = cast(QApplication, QApplication.instance())
    assert app is not None
    return app.style().standardIcon(fallback)
