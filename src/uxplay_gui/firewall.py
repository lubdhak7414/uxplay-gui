"""Three-state firewall helper + read-only firewall detection.

No Qt import — pure logic, testable without a display.

Three states (PLAN.md §1.1):
- CONTIGUOUS — ports line parsed, contiguous (e.g. -p 35000 → UDP/TCP 35000 35001 35002)
- NON_CONTIGUOUS_DISCRETE — ports line parsed, non-contiguous or UDP/TCP mismatch (bare -p → 6 legacy ports)
- NO_PORTS_LINE — no ports line seen (default config) → generic hint

All command lists always append ``sudo ufw allow 5353/udp`` for mDNS
(port-independent, 224.0.0.251 / ff02::fb).

Detection (SPEC.md §1.2) is read-only, degrading to ``unknown`` on missing
binary, permission denied, or timeout — it never runs sudo.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Sequence
from enum import Enum, auto


class State(Enum):
    """Firewall helper state derived from the ``using network ports`` line."""

    CONTIGUOUS = auto()
    NON_CONTIGUOUS_DISCRETE = auto()
    NO_PORTS_LINE = auto()


# Alias for callers that prefer the longer name.
FirewallState = State

DEFAULT_RANGE_START = 35000
DEFAULT_RANGE_END = 35002
DEFAULT_RANGE_STR = f"{DEFAULT_RANGE_START}:{DEFAULT_RANGE_END}"
MDNS_COMMAND = "sudo ufw allow 5353/udp"


# ---------------------------------------------------------------------------
# Helpers: contiguity + parsing
# ---------------------------------------------------------------------------


def _is_contiguous_list(ports: Sequence[int]) -> bool:
    if not ports:
        return False
    if len(set(ports)) != len(ports):
        return False
    uniq = sorted(set(ports))
    if len(uniq) == 1:
        return True
    return uniq == list(range(uniq[0], uniq[0] + len(uniq)))


def _parse_ports_line_raw(line: str) -> tuple[list[int], list[int]] | None:
    if "using network ports" not in line:
        return None
    udp_match = re.search(r"UDP\s+([0-9 ]+)", line)
    tcp_match = re.search(r"TCP\s+([0-9 ]+)", line)
    if not udp_match or not tcp_match:
        return None
    try:
        udp_ports = [int(t) for t in udp_match.group(1).strip().split() if t]
        tcp_ports = [int(t) for t in tcp_match.group(1).strip().split() if t]
    except ValueError:
        return None
    if not udp_ports or not tcp_ports:
        return None
    return udp_ports, tcp_ports


# ---------------------------------------------------------------------------
# ports_state
# ---------------------------------------------------------------------------


def ports_state(
    udp_ports: Sequence[int] | dict[str, list[int]] | str | None = None,
    tcp_ports: Sequence[int] | None = None,
    raw_line: str | None = None,
    raw_line_or_none: str | None = None,
) -> State:
    """Determine the firewall helper state.

    Recommended call::

        ports_state(udp_ports, tcp_ports, raw_line)

    where *udp_ports* / *tcp_ports* are the parsed lists from
    :func:`uxplay_gui.classifier.parse_ports_line` (or ``None``) and
    *raw_line* is the raw ``using network ports ...`` line if available.

    For convenience, also accepts:

    - ``ports_state(raw_line_string)`` — first arg is the raw line.
    - ``ports_state({"udp": [...], "tcp": [...]})`` — first arg is the dict
      returned by :func:`parse_ports_line`.
    - ``ports_state(udp, tcp)`` without a raw line.

    Returns NO_PORTS_LINE when no ports information is available.
    """
    # Alias for spec's keyword name: raw_line_or_none
    if raw_line is None and raw_line_or_none is not None:
        raw_line = raw_line_or_none
    # Convenience overload: single string argument is the raw line.
    if isinstance(udp_ports, str) and tcp_ports is None and raw_line is None:
        raw_line = udp_ports
        udp_ports = None

    # Convenience overload: first arg is a dict like {"udp": [...], "tcp": [...]}
    if isinstance(udp_ports, dict):
        d: dict[str, list[int]] = udp_ports
        udp_candidate = d.get("udp")
        if udp_candidate is None:
            udp_candidate = d.get("udp_ports")
        tcp_candidate = d.get("tcp")
        if tcp_candidate is None:
            tcp_candidate = d.get("tcp_ports")
        if udp_candidate is None and tcp_candidate is None:
            # Fallback: maybe the dict is {"all": [...]}
            raw_val = d.get("raw_line")
            if isinstance(raw_val, str):
                raw_line = raw_line or raw_val
        else:
            udp_ports = udp_candidate
            tcp_ports = tcp_candidate

    # If still no udp/tcp but raw_line is present, try to parse it.
    if (udp_ports is None or tcp_ports is None) and raw_line is not None:
        parsed = _parse_ports_line_raw(raw_line)
        if parsed is not None:
            # Only fill in missing side; if caller already gave one side, keep it.
            if udp_ports is None:
                udp_ports = parsed[0]
            if tcp_ports is None:
                tcp_ports = parsed[1]
        else:
            # Raw line didn't look like a ports line.
            if udp_ports is None and tcp_ports is None:
                return State.NO_PORTS_LINE

    # No ports at all -> NO_PORTS_LINE
    if udp_ports is None and tcp_ports is None:
        return State.NO_PORTS_LINE
    # Narrow union after overload handling: at this point udp_ports is Sequence[int] | None
    if isinstance(udp_ports, (dict, str)):  # defensive
        return State.NO_PORTS_LINE
    # Normalise to lists for checks; treat empty as NO_PORTS_LINE.
    udp_list: list[int] = list(udp_ports) if udp_ports is not None else []
    tcp_list: list[int] = list(tcp_ports) if tcp_ports is not None else []
    if not udp_list or not tcp_list:
        return State.NO_PORTS_LINE

    # Mismatched lengths => discrete (also catches non-standard counts).
    if len(udp_list) != len(tcp_list):
        return State.NON_CONTIGUOUS_DISCRETE

    # Duplicate ports in either list => discrete
    if len(set(udp_list)) != len(udp_list) or len(set(tcp_list)) != len(tcp_list):
        return State.NON_CONTIGUOUS_DISCRETE

    combined: list[int] = sorted(set(udp_list + tcp_list))
    # Non-contiguous combined set => discrete
    if combined != list(range(combined[0], combined[0] + len(combined))):
        return State.NON_CONTIGUOUS_DISCRETE

    # Combined is contiguous but UDP vs TCP sets differ => discrete
    if set(udp_list) != set(tcp_list):
        return State.NON_CONTIGUOUS_DISCRETE

    # Otherwise both lists together form a single contiguous range with same members.
    if not _is_contiguous_list(udp_list) or not _is_contiguous_list(tcp_list):
        return State.NON_CONTIGUOUS_DISCRETE

    return State.CONTIGUOUS


# ---------------------------------------------------------------------------
# firewall_commands / firewall_summary
# ---------------------------------------------------------------------------


def _normalise_ports(
    ports: dict[str, list[int]] | tuple[Sequence[int], Sequence[int]] | Sequence[int] | None,
) -> tuple[list[int], list[int]]:
    if ports is None:
        return [], []
    if isinstance(ports, dict):
        d: dict[str, list[int]] = ports
        udp = d.get("udp")
        if udp is None:
            udp = d.get("udp_ports")
        tcp = d.get("tcp")
        if tcp is None:
            tcp = d.get("tcp_ports")
        if udp is None:
            udp = []
        if tcp is None:
            tcp = []
        # Fallback for {"all": [...]} — treat as both sides same
        if not udp and not tcp and "all" in d:
            all_ports = d["all"]
            return list(all_ports), list(all_ports)
        return list(udp), list(tcp)
    if isinstance(ports, tuple) and len(ports) == 2:
        a, b = ports
        if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
            return list(a), list(b)
    if isinstance(ports, (list, tuple)):
        # Single list -> treat as range for CONTIGUOUS fallback
        lst = list(ports)
        return lst, lst
    return [], []


def firewall_commands(
    state: State,
    ports: dict[str, list[int]] | tuple[Sequence[int], Sequence[int]] | Sequence[int] | None = None,
) -> list[str]:
    """Return copyable ``ufw`` commands for *state*.

    *ports* is optional.  For CONTIGUOUS it should provide the actual range
    so the correct ``min:max`` is emitted; when absent or empty the generic
    ``35000:35002`` range is used.  For NON_CONTIGUOUS it should provide the
    discrete UDP/TCP lists (e.g. ``{"udp": [7011, 6001, 6000], "tcp": [...]}``).

    All results always end with ``sudo ufw allow 5353/udp``.
    """
    if state is State.NO_PORTS_LINE:
        return [
            f"sudo ufw allow {DEFAULT_RANGE_STR}/tcp",
            f"sudo ufw allow {DEFAULT_RANGE_STR}/udp",
            MDNS_COMMAND,
        ]
    if state is State.CONTIGUOUS:
        udp, tcp = _normalise_ports(ports)
        combined: list[int] = sorted(set(udp + tcp)) if (udp or tcp) else []
        if combined and _is_contiguous_list(combined):
            lo = combined[0]
            hi = combined[-1]
            range_str = f"{lo}:{hi}" if lo != hi else str(lo)
        else:
            range_str = DEFAULT_RANGE_STR
        return [
            f"sudo ufw allow {range_str}/tcp",
            f"sudo ufw allow {range_str}/udp",
            MDNS_COMMAND,
        ]
    # NON_CONTIGUOUS_DISCRETE
    udp, tcp = _normalise_ports(ports)
    cmds: list[str] = []
    # Preserve caller order for predictability; typically as-measured order
    for p in udp:
        cmds.append(f"sudo ufw allow {p}/udp")
    for p in tcp:
        cmds.append(f"sudo ufw allow {p}/tcp")
    if MDNS_COMMAND not in cmds:
        cmds.append(MDNS_COMMAND)
    return cmds


def commands_for(tool: str, base_port: int | None) -> list[str]:
    """Commands for the detected firewall *tool* and a fixed base port.

    ``base_port=None`` means the automatic port: uxplay picks different ports
    on every start, so only the mDNS rule can be offered.
    """
    ports = None if base_port is None else f"{base_port}-{base_port + 2}"
    if tool == "firewalld":
        add = "sudo firewall-cmd --permanent"
        cmds = [f"{add} --add-port={ports}/{proto}" for proto in ("tcp", "udp") if ports]
        return [*cmds, f"{add} --add-service=mdns", "sudo firewall-cmd --reload"]
    if tool == "nft":
        add = "sudo nft add rule inet filter input"
        cmds = [f"{add} {proto} dport {ports} accept" for proto in ("tcp", "udp") if ports]
        return [*cmds, f"{add} udp dport 5353 accept"]
    if base_port is None:
        return [MDNS_COMMAND]
    rng = f"{base_port}:{base_port + 2}"
    return [f"sudo ufw allow {rng}/tcp", f"sudo ufw allow {rng}/udp", MDNS_COMMAND]


def firewall_summary(state: State) -> str:
    """Human-readable summary for the UI status line."""
    if state is State.CONTIGUOUS:
        return "Firewall: exact ports detected — copy the commands below."
    if state is State.NON_CONTIGUOUS_DISCRETE:
        return (
            "Firewall: discrete legacy ports detected (bare -p) — "
            "copy the six per-port commands below."
        )
    # NO_PORTS_LINE
    return (
        "Firewall: no ports line seen — showing generic 35000-35002. "
        'Tick "Fixed network port" for exact commands.'
    )


# ---------------------------------------------------------------------------
# Read-only detection helpers
# ---------------------------------------------------------------------------


def _run(cmd: list[str], timeout: float = 3.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError, OSError, subprocess.TimeoutExpired:
        return None


def _detect_ufw() -> dict[str, object] | None:
    if shutil.which("ufw") is None:
        return None
    result = _run(["ufw", "status"])
    if result is None:
        return {"tool": "ufw", "active": "unknown", "detail": "ufw not executable"}
    out = (result.stdout + result.stderr).strip()
    low = out.lower()
    if "status: active" in low:
        return {"tool": "ufw", "active": True, "detail": out}
    if "status: inactive" in low:
        return {"tool": "ufw", "active": False, "detail": out}
    # Permission / warning paths — degrade to unknown but keep tool = ufw
    if "permission" in low or "warn" in low or "error" in low:
        return {"tool": "ufw", "active": "unknown", "detail": out or "permission denied"}
    if result.returncode != 0:
        return {"tool": "ufw", "active": "unknown", "detail": out or f"exit {result.returncode}"}
    # Unparseable output -> unknown
    return {"tool": "ufw", "active": "unknown", "detail": out or "unparseable ufw status"}


def _detect_firewalld() -> dict[str, object] | None:
    if shutil.which("firewall-cmd") is None:
        return None
    result = _run(["firewall-cmd", "--state"])
    if result is None:
        return {"tool": "firewalld", "active": "unknown", "detail": "firewall-cmd not executable"}
    out = (result.stdout + result.stderr).strip()
    low = out.lower()
    if result.returncode == 0 and "running" in low:
        return {"tool": "firewalld", "active": True, "detail": out}
    if "not running" in low:
        return {"tool": "firewalld", "active": False, "detail": out}
    if result.returncode != 0:
        # firewalld not running is the common non-zero case
        if "not running" in low:
            return {"tool": "firewalld", "active": False, "detail": out}
        return {"tool": "firewalld", "active": False, "detail": out or f"exit {result.returncode}"}
    return {"tool": "firewalld", "active": "unknown", "detail": out or "unknown firewalld state"}


def _detect_nft() -> dict[str, object] | None:
    if shutil.which("nft") is None:
        return None
    result = _run(["nft", "list", "ruleset"])
    if result is None:
        return {"tool": "nft", "active": "unknown", "detail": "nft not executable"}
    out = (result.stdout + result.stderr).strip()
    low = out.lower()
    if "permission" in low or "operation not permitted" in low:
        return {
            "tool": "nft",
            "active": "unknown",
            "detail": "permission denied — run with sudo to inspect ruleset",
        }
    if result.returncode == 0:
        # Success means nft is present. Whether a ruleset is active is ambiguous
        # without root, so we report unknown rather than guessing.
        detail = out[:500] if out else "nft ruleset listed (empty)"
        return {"tool": "nft", "active": "unknown", "detail": detail}
    # Non-zero without permission hint
    return {"tool": "nft", "active": "unknown", "detail": out or f"exit {result.returncode}"}


def detect_firewall() -> dict[str, object]:
    """Read-only firewall detection, degrading to ``unknown``.

    Checks ``ufw status``, ``firewall-cmd --state``, ``nft list ruleset``
    where the binary exists.  Never raises, never runs sudo.
    Returns ``{"tool": ..., "active": bool|"unknown", "detail": str}``.
    """
    # Order: ufw -> firewalld -> nft, preferring the most common on Arch (ufw)
    # but returning the first *present* tool even if its state is unknown,
    # so the UI can show "ufw (unknown)" rather than falling through to unknown.
    for detector in (_detect_ufw, _detect_firewalld, _detect_nft):
        try:
            info = detector()
        except Exception:  # noqa: BLE001, S112
            continue
        if info is not None:
            return info
    return {
        "tool": "unknown",
        "active": "unknown",
        "detail": "No supported firewall tool found (ufw, firewalld, nft)",
    }


__all__ = [
    "DEFAULT_RANGE_STR",
    "MDNS_COMMAND",
    "FirewallState",
    "State",
    "commands_for",
    "detect_firewall",
    "firewall_commands",
    "firewall_summary",
    "ports_state",
]
