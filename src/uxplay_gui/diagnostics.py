"""`--diagnostics` support: environment dump with credential redaction.

No Qt import. PLAN.md S:2.3 — the effective rc file can contain a device
password, a pin, a MAC, an allow/block deviceID, and a key path, so this
must redact before anything is printed or pasted into a public issue.
"""

from __future__ import annotations

import os
import platform
import re

from uxplay_gui.mdns import detect_mdns, mdns_status_text

REDACTED_FLAGS = ("pw", "pin", "m", "allow", "block", "key", "reg")

_REDACT_RES = [re.compile(rf"^(?P<flag>{flag})(\s+.*)?$") for flag in REDACTED_FLAGS]


def redact_rc_line(line: str) -> str:
    """Redact a sensitive flag's value on one rendered rc-file line."""
    for flag, pattern in zip(REDACTED_FLAGS, _REDACT_RES):
        match = pattern.match(line)
        if match:
            return f"{flag} <redacted>"
    return line


def redact_rc_text(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(line if line.startswith("#") else redact_rc_line(line) for line in lines)


ENV_VARS = (
    "XDG_SESSION_TYPE",
    "XDG_CURRENT_DESKTOP",
    "QT_QPA_PLATFORM",
    "QT_QPA_PLATFORMTHEME",
    "WAYLAND_DISPLAY",
    "DISPLAY",
)


def collect_environment() -> dict[str, str]:
    info = {var: os.environ.get(var, "") for var in ENV_VARS}
    info["python_version"] = platform.python_version()
    info["platform"] = platform.platform()
    # A missing/inactive mDNS responder (avahi-daemon or systemd-resolved) is
    # one of the most common reasons uxplay fails to advertise or connect —
    # worth having in every bug report without the user needing to know to ask.
    try:
        info["mdns_status"] = mdns_status_text(detect_mdns())
    except Exception:
        info["mdns_status"] = "(mDNS detection unavailable)"
    return info


def format_diagnostics(env: dict[str, str], redacted_rc_text: str) -> str:
    lines = [f"{key}={value}" for key, value in env.items()]
    lines.append("")
    lines.append("--- effective rc file (redacted) ---")
    lines.append(redacted_rc_text)
    return "\n".join(lines)
