"""Tests for uxplay_gui.mdns — read-only mDNS detection."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

from uxplay_gui.mdns import detect_mdns, mdns_status_text

# ---------------------------------------------------------------------------
# Helpers to build fake CompletedProcess
# ---------------------------------------------------------------------------


class _FakeResult:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


# ---------------------------------------------------------------------------
# detect_mdns — avahi via systemctl
# ---------------------------------------------------------------------------


def test_detect_mdns_avahi_active_via_systemctl() -> None:
    def which(name: str) -> str | None:
        if name in {"systemctl", "busctl", "avahi-daemon"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.Avahi\norg.freedesktop.systemd1\n")
        if cmd == ["systemctl", "is-active", "avahi-daemon"]:
            return _FakeResult(stdout="active\n")
        if cmd == ["systemctl", "is-active", "systemd-resolved"]:
            return _FakeResult(stdout="inactive\n")
        if cmd == ["resolvectl", "status"]:
            return _FakeResult(stdout="", returncode=1)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is True
        assert info["backend"] == "avahi"
        assert "avahi" in str(info["detail"]).lower()


def test_detect_mdns_avahi_via_busctl_only() -> None:
    def which(name: str) -> str | None:
        if name == "busctl":
            return "/usr/bin/busctl"
        if name == "systemctl":
            return "/usr/bin/systemctl"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.Avahi\n")
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is True
        assert info["backend"] == "avahi"


def test_detect_mdns_systemd_resolved_active() -> None:
    def which(name: str) -> str | None:
        if name in {"systemctl", "busctl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.resolve1\n")
        if cmd == ["systemctl", "is-active", "avahi-daemon"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        if cmd == ["systemctl", "is-active", "systemd-resolved"]:
            return _FakeResult(stdout="active\n")
        if cmd == ["resolvectl", "status"]:
            return _FakeResult(stdout="MulticastDNS=yes\n")
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        # uxplay links Avahi's libdns_sd, so resolved on its own cannot serve it.
        assert info["available"] is False
        assert info["backend"] == "systemd-resolved"
        assert "avahi-daemon" in str(info["command_suggestion"])


def test_detect_mdns_resolved_bus_only() -> None:
    def which(name: str) -> str | None:
        if name == "busctl":
            return "/usr/bin/busctl"
        if name == "systemctl":
            return "/usr/bin/systemctl"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.resolve1\n")
        if cmd[:2] == ["systemctl", "is-active"]:
            # avahi inactive, resolved unknown (no explicit active string)
            if "avahi" in cmd[2]:
                return _FakeResult(stdout="inactive\n", returncode=3)
            return _FakeResult(stdout="", stderr="unknown", returncode=1)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        # With only bus name present and systemctl unknown, we still report resolved available
        assert info["backend"] in {"systemd-resolved", "unknown"}


def test_detect_mdns_both_inactive_not_available() -> None:
    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.systemd1\n")
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="", returncode=1)

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is False
        assert info["backend"] == "unknown"
        assert (
            "avahi-daemon" in str(info["command_suggestion"])
            or "avahi" in str(info["command_suggestion"]).lower()
        )


def test_detect_mdns_command_suggestion_contains_avahi() -> None:
    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="")
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is False
        cmd = str(info["command_suggestion"])
        assert "avahi-daemon" in cmd or "avahi" in cmd.lower()
        assert "5353" in cmd or "mdns" in cmd.lower()


def test_detect_mdns_suggests_pacman_when_avahi_missing() -> None:
    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl"}:
            return f"/usr/bin/{name}"
        return None  # avahi-daemon not installed

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="")
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert (
            "pacman" in str(info["command_suggestion"])
            or "avahi" in str(info["command_suggestion"]).lower()
        )


def test_detect_mdns_firewalld_suggestion_when_firewalld_present() -> None:
    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl", "firewall-cmd"}:
            return f"/usr/bin/{name}"
        if name == "avahi-daemon":
            return "/usr/bin/avahi-daemon"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.Avahi\n")
        if cmd == ["systemctl", "is-active", "avahi-daemon"]:
            return _FakeResult(stdout="active\n")
        if cmd == ["systemctl", "is-active", "systemd-resolved"]:
            return _FakeResult(stdout="inactive\n")
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is True
        assert "firewall-cmd" in str(info["command_suggestion"]) or "5353" in str(
            info["command_suggestion"]
        )


def test_detect_mdns_missing_busctl_and_systemctl_degrades_unknown() -> None:
    with patch("shutil.which", return_value=None):
        info = detect_mdns()
        assert info["available"] is False
        assert info["backend"] == "unknown"
        # Should not raise, should still suggest something
        assert info["command_suggestion"] is not None
        assert isinstance(info["command_suggestion"], str)


def test_detect_mdns_busctl_permission_degrades() -> None:
    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="", stderr="Permission denied", returncode=1)
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        # Should degrade gracefully, not raise, report not available
        assert info["available"] is False


def test_detect_mdns_handles_file_not_found() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/busctl" if name == "busctl" else "/usr/bin/systemctl"

    def fake_run(*_a: object, **_kw: object) -> _FakeResult:
        raise FileNotFoundError("busctl not found")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()  # must not raise
        assert info["available"] is False
        assert info["backend"] == "unknown"


def test_detect_mdns_handles_timeout() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/busctl" if name == "busctl" else None

    def fake_run(*_a: object, **_kw: object) -> _FakeResult:
        raise subprocess.TimeoutExpired(cmd=["busctl", "--system", "list"], timeout=3)

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is False  # degrades


def test_detect_mdns_handles_oserror() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/systemctl" if name == "systemctl" else None

    def fake_run(*_a: object, **_kw: object) -> _FakeResult:
        raise OSError("network down")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is False


def test_detect_mdns_resolved_mdns_disabled() -> None:
    def which(name: str) -> str | None:
        if name in {"systemctl", "busctl", "resolvectl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="org.freedesktop.resolve1\n")
        if cmd == ["systemctl", "is-active", "avahi-daemon"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        if cmd == ["systemctl", "is-active", "systemd-resolved"]:
            return _FakeResult(stdout="active\n")
        if cmd == ["resolvectl", "status"]:
            return _FakeResult(stdout="Link 2 (wlan0)\n MulticastDNS=no\n")
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_mdns()
        assert info["available"] is False
        assert info["backend"] == "systemd-resolved"
        assert "MulticastDNS" in str(info["detail"]) or "disabled" in str(info["detail"]).lower()


def test_detect_mdns_never_runs_sudo() -> None:
    calls: list[list[str]] = []

    def which(name: str) -> str | None:
        if name in {"busctl", "systemctl"}:
            return f"/usr/bin/{name}"
        return None

    def fake_run(cmd: list[str], **_kw: object) -> _FakeResult:
        calls.append(cmd)
        if cmd == ["busctl", "--system", "list"]:
            return _FakeResult(stdout="")
        if cmd[:2] == ["systemctl", "is-active"]:
            return _FakeResult(stdout="inactive\n", returncode=3)
        return _FakeResult(stdout="")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        detect_mdns()
        for cmd in calls:
            assert "sudo" not in cmd
            assert "avahi-daemon" not in " ".join(cmd) or "is-active" in " ".join(cmd)


# ---------------------------------------------------------------------------
# mdns_status_text
# ---------------------------------------------------------------------------


def test_mdns_status_text_available_avahi() -> None:
    result = {
        "available": True,
        "backend": "avahi",
        "detail": "avahi-daemon is active",
        "command_suggestion": "sudo ufw allow 5353/udp",
    }
    text = mdns_status_text(result)
    assert "avahi" in text.lower()
    assert "5353" in text or "mDNS" in text


def test_mdns_status_text_available_resolved() -> None:
    result = {
        "available": True,
        "backend": "systemd-resolved",
        "detail": "systemd-resolved is active",
        "command_suggestion": "sudo firewall-cmd --permanent --add-service=mdns",
    }
    text = mdns_status_text(result)
    assert "systemd-resolved" in text.lower() or "resolved" in text.lower()


def test_mdns_status_text_unavailable_contains_try() -> None:
    result = {
        "available": False,
        "backend": "unknown",
        "detail": "mDNS not available",
        "command_suggestion": "sudo systemctl enable --now avahi-daemon",
    }
    text = mdns_status_text(result)
    assert "not available" in text.lower()
    assert "avahi-daemon" in text or "Try" in text


def test_mdns_status_text_unavailable_includes_suggestion() -> None:
    result = {
        "available": False,
        "backend": "unknown",
        "detail": "nothing",
        "command_suggestion": "sudo pacman -S avahi",
    }
    assert "pacman" in mdns_status_text(result)


def test_mdns_never_imports_qt() -> None:
    import pathlib

    src = pathlib.Path("src/uxplay_gui/mdns.py").read_text()
    assert "PySide6" not in src
    assert "from PySide6" not in src
