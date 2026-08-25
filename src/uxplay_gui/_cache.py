"""Tiny on-disk JSON cache, shared by helpdoc.py and probe.py.

No Qt import. A corrupt, missing, or unreadable cache entry is always
treated as a miss, never an error — caching here is a speed optimization,
not a correctness dependency, so callers just re-probe on any failure.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "uxplay-gui"


def read(path: Path) -> object | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def write(path: Path, data: object) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
    except OSError:
        pass
