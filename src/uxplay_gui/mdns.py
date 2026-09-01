"""Read-only mDNS availability detection.

No Qt import — pure logic, testable without a display.

mDNS (RFC 6762) uses UDP 5353 to 224.0.0.251 / ff02::fb.  On Linux it is
typically provided by either:

- Avahi (``avahi-daemon``) — ``org.freedesktop.Avahi`` on the system bus,
  ``systemctl is-active avahi-daemon``.
- systemd-resolved — ``org.freedesktop.resolve1`` on the system bus,
  ``systemctl is-active systemd-resolved`` (with ``MulticastDNS=yes`` per
  link, but we degrade gracefully if ``resolvectl`` is absent).

On Arch these two conflict: only one can bind to 5353.  Detection must handle
that without privilege and degrade to ``unknown`` when busctl/systemctl are
absent or permission is denied.

Firewall interaction (for the copyable command, not executed):
- UFW: ``sudo ufw allow 5353/udp``
- firewalld: ``sudo firewall-cmd --permanent --add-service=mdns`` (reload)
- nft: ``udp dport 5353 accept`` (e.g. ``sudo nft add rule inet filter input udp dport 5353 accept``)

This module never runs sudo, never starts/stops a daemon — it only detects
and suggests a copy-pasteable command.
"""

from __future__ import annotations

import shutil
import subprocess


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


def _check_busctl() -> tuple[bool, bool, str]:
    """Return (has_avahi_bus, has_resolved_bus, detail)."""
    if shutil.which("busctl") is None:
        return False, False, "busctl not found"
    result = _run(["busctl", "--system", "list"])
    if result is None:
        return False, False, "busctl not executable"
    if result.returncode != 0:
        out = (result.stdout + result.stderr).strip().lower()
        if "permission" in out or "not permitted" in out:
            return False, False, "permission denied for busctl"
        return False, False, out or f"busctl exit {result.returncode}"
    out = result.stdout
    has_avahi = "org.freedesktop.Avahi" in out
    has_resolved = "org.freedesktop.resolve1" in out
    return has_avahi, has_resolved, out[:2000]


def _is_active_systemd_unit(unit: str) -> tuple[bool | None, str]:
    """Check ``systemctl is-active <unit>``.

    Returns (True if active, False if inactive, None if unknown) and detail.
    """
    if shutil.which("systemctl") is None:
        return None, "systemctl not found"
    result = _run(["systemctl", "is-active", unit])
    if result is None:
        return None, f"systemctl not executable for {unit}"
    out = result.stdout.strip()
    low = out.lower()
    if low == "active":
        return True, out
    if low in {"inactive", "failed", "activating", "deactivating", "unknown"}:
        return False, out
    # Non-zero with message like "inactive" already handled; fallback
    if result.returncode != 0 and low in {"inactive", "unknown"}:
        return False, out
    if result.returncode != 0:
        # Some systems report "inactive" via exit code 3 with empty stdout
        err = (result.stdout + result.stderr).strip().lower()
        if "inactive" in err or "not running" in err or "could not" in err:
            return False, err
        return None, err or f"exit {result.returncode}"
    return None, out or f"exit {result.returncode}"


def _resolvectl_has_mdns() -> tuple[bool | None, str]:
    if shutil.which("resolvectl") is None:
        return None, "resolvectl not found"
    result = _run(["resolvectl", "status"])
    if result is None:
        return None, "resolvectl not executable"
    if result.returncode != 0:
        return None, (result.stdout + result.stderr).strip()[:500] or f"exit {result.returncode}"
    low = result.stdout.lower()
    if "multicastdns" in low or "mdns" in low:
        # Look for explicit yes/no
        if "multicastdns=yes" in low or "mdns=yes" in low:
            return True, "MulticastDNS=yes"
        if "multicastdns=no" in low or "mdns=no" in low:
            return False, "MulticastDNS=no"
        # Mentioned but not explicit -> assume available
        return True, "mDNS mentioned in resolvectl status"
    return None, "no mDNS info in resolvectl status"


def detect_mdns() -> dict[str, object]:
    """Read-only mDNS detection, degrading to unknown.

    Returns ``{"available": bool, "backend": str, "detail": str, "command_suggestion": str}``
    where ``backend`` is one of ``avahi``, ``systemd-resolved``, ``unknown``.
    Never raises, never runs sudo.
    """
    # Check bus first (no privilege needed for read)
    has_avahi_bus, has_resolved_bus, bus_detail = _check_busctl()

    avahi_active, avahi_detail = _is_active_systemd_unit("avahi-daemon")
    resolved_active, resolved_detail = _is_active_systemd_unit("systemd-resolved")

    # resolved mDNS hint via resolvectl (best effort)
    resolved_mdns, resolvectl_detail = _resolvectl_has_mdns()

    # Decision: avahi wins if any signal says it's active/present
    # (bus name is authoritative when present, systemctl active is also).
    if avahi_active is True or has_avahi_bus:
        if avahi_active is True:
            detail = f"avahi-daemon is active ({avahi_detail})"
            if has_avahi_bus:
                detail += " — org.freedesktop.Avahi on bus"
        else:
            # Bus name present despite systemctl saying otherwise (e.g.
            # socket-activated) — don't claim "active" while quoting the
            # unit's own contradicting status right next to it.
            detail = f"avahi's D-Bus name is present (systemd unit reports: {avahi_detail})"
        # Suggest firewall opening too, since firewall can block 5353 even with avahi running
        suggestion = "sudo ufw allow 5353/udp  # mDNS 224.0.0.251/ff02::fb UDP 5353"
        # If firewalld is the active firewall, suggest its mdns service instead
        if shutil.which("firewall-cmd") is not None:
            # Don't run firewall-cmd here; just hint that mdns service exists
            suggestion = "sudo ufw allow 5353/udp  # or: sudo firewall-cmd --permanent --add-service=mdns && sudo firewall-cmd --reload"
        return {
            "available": True,
            "backend": "avahi",
            "detail": detail,
            "command_suggestion": suggestion,
        }

    # systemd-resolved path: active and (bus present or resolvectl says mdns)
    if resolved_active is True:
        # If resolved is active, mDNS is generally available via resolved
        # unless resolvectl explicitly says no.
        if resolved_mdns is False:
            # resolved active but mdns disabled per-link
            return {
                "available": False,
                "backend": "systemd-resolved",
                "detail": "systemd-resolved is active but MulticastDNS is disabled (see resolvectl status)",
                "command_suggestion": "sudo resolvectl mdns <interface> yes  # then: sudo ufw allow 5353/udp",
            }
        detail = f"systemd-resolved is active ({resolved_detail})"
        if has_resolved_bus:
            detail += " — org.freedesktop.resolve1 on bus"
        if resolvectl_detail and "MulticastDNS" in resolvectl_detail:
            detail += f" — {resolvectl_detail}"
        # Note the Arch conflict
        if avahi_active is False:
            detail += " (avahi-daemon inactive — only one can own UDP 5353 on Arch)"
        suggestion = (
            "sudo firewall-cmd --permanent --add-service=mdns && sudo firewall-cmd --reload"
            "  # or: sudo ufw allow 5353/udp"
        )
        return {
            "available": True,
            "backend": "systemd-resolved",
            "detail": detail,
            "command_suggestion": suggestion,
        }

    # Bus indicates resolved but systemctl says unknown/inactive — still hint
    if has_resolved_bus and resolved_active is not False:
        return {
            "available": True,
            "backend": "systemd-resolved",
            "detail": "systemd-resolved bus name present (org.freedesktop.resolve1)",
            "command_suggestion": "sudo ufw allow 5353/udp  # ensure UDP 5353 to 224.0.0.251 is allowed",
        }

    # Nothing available — suggest avahi
    if shutil.which("avahi-daemon") is not None:
        suggestion = "sudo systemctl enable --now avahi-daemon && sudo ufw allow 5353/udp"
    else:
        suggestion = "sudo pacman -S avahi && sudo systemctl enable --now avahi-daemon && sudo ufw allow 5353/udp"
    # Refine suggestion for firewalld hosts
    if shutil.which("firewall-cmd") is not None:
        suggestion += "  # or firewalld: sudo firewall-cmd --permanent --add-service=mdns && sudo firewall-cmd --reload"
    # For nft hosts, add nft hint
    if shutil.which("nft") is not None and shutil.which("firewall-cmd") is None:
        suggestion += "  # or nft: sudo nft add rule inet filter input udp dport 5353 accept"

    # Detail: explain what was checked and why we degraded if tools missing
    if avahi_active is None and resolved_active is None and "not found" in bus_detail:
        detail = "mDNS not available — cannot detect (busctl/systemctl not found)"
    else:
        detail = (
            f"mDNS not available — avahi-daemon {avahi_detail}, "
            f"systemd-resolved {resolved_detail} "
            f"(bus: {bus_detail[:120] if bus_detail else 'no bus info'})"
        )
        # Keep detail bounded
        if len(detail) > 800:
            detail = detail[:800]

    return {
        "available": False,
        "backend": "unknown",
        "detail": detail,
        "command_suggestion": suggestion,
    }


def mdns_status_text(result: dict[str, object]) -> str:
    """Human-readable status line for the UI."""
    available = bool(result.get("available"))
    backend = str(result.get("backend", "unknown"))
    detail = str(result.get("detail", ""))
    suggestion = str(result.get("command_suggestion", ""))

    if available:
        if backend == "avahi":
            return f"mDNS available via avahi (UDP 5353 to 224.0.0.251/ff02::fb) — {detail}"
        if backend == "systemd-resolved":
            return f"mDNS available via systemd-resolved (UDP 5353) — {detail}"
        return f"mDNS available via {backend} — {detail}"
    # Not available
    base = f"mDNS not available ({backend}) — {detail}".strip()
    if suggestion:
        base += f"  Try: {suggestion}"
    return base


__all__ = ["detect_mdns", "mdns_status_text"]
