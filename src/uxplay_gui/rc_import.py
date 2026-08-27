"""Detect a pre-existing `~/.uxplayrc` for the one-shot import offer
(SPEC.md S:9.4). No Qt import.
"""

from __future__ import annotations

import os
from pathlib import Path


def find_existing_rc() -> str | None:
    """First of $UXPLAYRC, ~/.uxplayrc, ~/.config/uxplayrc that exists as a
    file. Never read here -- this only answers "should we offer to import".
    """
    candidates = [
        os.environ.get("UXPLAYRC"),
        str(Path.home() / ".uxplayrc"),
        str(Path.home() / ".config" / "uxplayrc"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None
