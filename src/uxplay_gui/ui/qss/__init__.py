"""QSS loader: palette-aware tokens + components, fail-safe."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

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


def apply_qss(app: QApplication) -> None:
    """Apply QSS to *app*; on any error leave stylesheet unchanged."""
    qss = load_qss()
    if not qss.strip():
        return
    try:
        # Preserve any existing stylesheet (platform plugin may have set one)
        existing = app.styleSheet()
        app.setStyleSheet((existing + "\n" + qss) if existing else qss)
    except Exception:  # noqa: BLE001, S110
        pass
