"""Filesystem locations the GUI owns. No Qt import."""

from __future__ import annotations

from pathlib import Path

CONFIG_DIR = Path.home() / ".config" / "uxplay-gui"
RC_PATH = CONFIG_DIR / "uxplayrc"

SETTINGS_ORG = "uxplay-gui"
SETTINGS_APP = "uxplay-gui"
