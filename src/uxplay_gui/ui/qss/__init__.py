"""QSS loader: light palette plus tokens + components, fail-safe."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


def _read_text(name: str) -> str:
    # Try importlib.resources first (installed as package data), fallback to file path.
    try:
        ref = resources.files("uxplay_gui.ui.qss").joinpath(name)
        return ref.read_text(encoding="utf-8")
    except Exception:  # noqa: BLE001, S110
        pass
    # Dev fallback: relative to this file
    here = Path(__file__).with_name(name)
    if here.exists():
        return here.read_text(encoding="utf-8")
    return ""


def load_qss() -> str:
    """Return concatenated QSS, never raising; parse error → empty string fallback."""
    try:
        tokens = _read_text("tokens.qss")
        comps = _read_text("components.qss")
        qss = (tokens + "\n" + comps).strip()
        return qss
    except Exception:  # noqa: BLE001
        return ""


def _light_palette() -> QPalette:
    """The stylesheet paints light surfaces, so the text colours must be dark to match.

    Without this a dark desktop theme leaves its light text on them.
    """
    text = QColor("#1D1D1F")
    roles = QPalette.ColorRole
    palette = QPalette()
    for role, colour in (
        (roles.Window, QColor("#F5F5F7")),
        (roles.Base, QColor("#FFFFFF")),
        (roles.AlternateBase, QColor("#F5F5F7")),
        (roles.Button, QColor("#FFFFFF")),
        (roles.ToolTipBase, QColor("#FFFFFF")),
        (roles.WindowText, text),
        (roles.Text, text),
        (roles.ButtonText, text),
        (roles.ToolTipText, text),
        (roles.PlaceholderText, QColor("#6B7280")),
        (roles.Highlight, QColor("#0A84FF")),
        (roles.HighlightedText, QColor("#FFFFFF")),
    ):
        palette.setColor(role, colour)
    for role in (roles.WindowText, roles.Text, roles.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#8E8E93"))
    return palette


_LAST_APPLIED: str = ""


def apply_qss(app: QApplication) -> None:
    """Apply QSS to *app*; on any error leave stylesheet unchanged.

    Idempotent: repeated calls (e.g. on colorSchemeChanged) replace the
    previous QSS rather than appending duplicates.
    """
    global _LAST_APPLIED
    qss = load_qss()
    if not qss.strip():
        return
    try:
        app.setPalette(_light_palette())
        existing = app.styleSheet()
        # If we have applied before, remove the previous copy before re-adding
        if _LAST_APPLIED and _LAST_APPLIED in existing:
            existing = existing.replace(_LAST_APPLIED, "").strip()
            # Clean up stray newlines left by replace
            while "\n\n" in existing:
                existing = existing.replace("\n\n", "\n")
        # Don't double-apply if already present
        if qss in existing:
            _LAST_APPLIED = qss
            return
        new_sheet = (existing + "\n" + qss) if existing.strip() else qss
        app.setStyleSheet(new_sheet)
        _LAST_APPLIED = qss
    except Exception:  # noqa: BLE001, S110
        pass
