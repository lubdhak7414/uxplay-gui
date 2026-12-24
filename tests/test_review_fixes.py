"""Regression tests for the reviewed defects. uxplay is always a shell stand-in."""

from __future__ import annotations

import os
import subprocess
import time
from unittest.mock import patch

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox

from uxplay_gui import firewall, mdns, paths
from uxplay_gui.classifier import ServerState
from uxplay_gui.ui.main_window import MainWindow


@pytest.fixture(autouse=True)
def no_blocking_dialogs(monkeypatch):
    # Closing a running window asks for confirmation; never block a test on it.
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: yes)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for fmt in (QSettings.Format.NativeFormat, QSettings.Format.IniFormat):
        QSettings.setPath(fmt, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(paths, "CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(paths, "RC_PATH", tmp_path / "cfg" / "uxplayrc")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
    assert s.fileName().startswith(str(tmp_path))
    s.setValue("wizard_done", True)
    s.sync()
    return s


def _window(qtbot, tmp_path=None, script: str | None = None) -> MainWindow:
    window = MainWindow()
    qtbot.addWidget(window)
    if script is not None:
        fake = tmp_path / "fake.sh"
        fake.write_text("#!/bin/sh\n" + script + "\n")
        fake.chmod(0o755)
        window._uxplay_bin = str(fake)
    return window


def _finished(window: MainWindow) -> bool:
    return window._supervisor is None


# -- firewall commands -------------------------------------------------------


def test_automatic_port_only_offers_the_mdns_rule() -> None:
    assert firewall.commands_for("ufw", None) == ["sudo ufw allow 5353/udp"]


def test_commands_match_the_detected_firewall() -> None:
    assert firewall.commands_for("ufw", 41000)[0] == "sudo ufw allow 41000:41002/tcp"
    firewalld = firewall.commands_for("firewalld", 41000)
    assert "sudo firewall-cmd --permanent --add-port=41000-41002/udp" in firewalld
    assert firewalld[-1] == "sudo firewall-cmd --reload"
    nft = firewall.commands_for("nft", 41000)
    assert "sudo nft add rule inet filter input tcp dport 41000-41002 accept" in nft
    assert not any("ufw" in cmd for cmd in firewalld + nft)


@pytest.mark.parametrize("fixed", [False, True])
def test_wizard_shows_commands_for_firewalld(qtbot, settings, fixed) -> None:
    from uxplay_gui.option_model import OptionModel
    from uxplay_gui.ui.simple_wizard import PortFirewallPage

    model = OptionModel()
    if fixed:
        model.set("p?", "1")
        model.set("p", "41000")
    info = {"tool": "firewalld", "active": True, "detail": ""}
    with patch("uxplay_gui.ui.simple_wizard.detect_firewall", return_value=info):
        page = PortFirewallPage(model)
    qtbot.addWidget(page)
    assert all("firewall-cmd" in cmd for cmd in page._cmds)
    assert any("41000-41002" in cmd for cmd in page._cmds) == fixed
    assert not any("35000" in cmd for cmd in page._cmds)


def test_help_shows_the_chosen_port(qtbot, settings) -> None:
    window = _window(qtbot)
    with patch.object(QMessageBox, "information") as info:
        window._show_help()
        assert "35000" not in info.call_args[0][2]
        window._model.set("p?", "1")
        window._model.set("p", "41000")
        window._show_help()
        assert "41000-41002" in info.call_args[0][2]


# -- startup -----------------------------------------------------------------


def test_port_in_use_fails_and_stops_the_process(qtbot, settings, tmp_path) -> None:
    script = 'echo "*** ERROR: Error initialising socket 98"; exec sleep 30'
    window = _window(qtbot, tmp_path, script)
    window._start()
    qtbot.waitUntil(lambda: _finished(window), timeout=10000)
    assert window._state == ServerState.FAILED
    assert "already in use" in window.client_label.text()


def test_start_that_never_becomes_ready_times_out(qtbot, settings, tmp_path) -> None:
    window = _window(qtbot, tmp_path, "exec sleep 30")
    with patch("uxplay_gui.ui.main_window.START_TIMEOUT_MS", 200, create=True):
        window._start()
        qtbot.waitUntil(lambda: _finished(window), timeout=10000)
    assert window._state == ServerState.FAILED


def test_exit_after_running_is_not_called_a_failed_start(qtbot, settings) -> None:
    window = _window(qtbot)
    window._set_state(ServerState.STARTING)
    window._on_output("Initialized server socket(s)")
    window._on_process_finished()
    assert window._state == ServerState.FAILED
    assert "start" not in window.client_label.text().lower()


def test_lost_connection_goes_back_to_waiting(qtbot, settings) -> None:
    window = _window(qtbot)
    window._set_state(ServerState.RUNNING)
    window._on_output("connection request from Phone (iPhone) with deviceID = AA")
    window._on_output("*** ERROR lost connection with client (network problem?)")
    assert "Waiting" in window.client_label.text()


def test_stale_process_is_gone_before_returning() -> None:
    from uxplay_gui.supervisor import terminate_and_wait

    # Ignores SIGTERM, like a uxplay that is slow to let go of its ports.
    proc = subprocess.Popen(
        ["sh", "-c", 'trap "" TERM; echo ready; exec sleep 30'], stdout=subprocess.PIPE
    )
    assert proc.stdout is not None
    proc.stdout.readline()
    started = time.monotonic()
    terminate_and_wait(proc.pid, timeout=0.3)
    assert time.monotonic() - started >= 0.3
    assert os.waitpid(proc.pid, os.WNOHANG)[0] == proc.pid


# -- names and ports ---------------------------------------------------------


@pytest.mark.parametrize("name", ["", "Living Room"])
def test_advertised_name_is_the_one_shown(qtbot, settings, name) -> None:
    import socket

    window = _window(qtbot)
    window._model.set("n", name)
    options = {o.flag: o.value for o in window._build_options()}
    assert options["nh"] == ""
    assert options["n"] == (name or socket.gethostname())


@pytest.mark.parametrize("name", ["-foo", "a\u00a0b", """it's "x" """])
def test_unusable_name_is_explained(qtbot, settings, tmp_path, name) -> None:
    window = _window(qtbot, tmp_path, "exec sleep 30")
    window._model.set("n", name)
    with patch.object(QMessageBox, "warning") as warning:
        window._start()
    assert window._state == ServerState.STOPPED
    message = warning.call_args[0][2]
    assert "name" in message.lower() and "parser" not in message


def test_fixed_port_is_shown_at_launch_and_changes_wait_for_restart(qtbot, settings) -> None:
    settings.setValue("p?", "1")
    settings.setValue("p", "41000")
    settings.sync()
    window = _window(qtbot)
    assert "41000" in window.detail_label.text()
    window._running_port = ("1", "41000")
    window._set_state(ServerState.RUNNING)
    window._model.set("p", "42000")
    window._refresh_port_label()
    assert "after restart" in window.detail_label.text()


# -- mDNS, diagnostics, theme --------------------------------------------------


def _detect(bus: str, avahi: str, resolved: str = "inactive") -> dict[str, object]:
    def run(cmd: list[str], **_kw: object) -> subprocess.CompletedProcess[str]:
        out = ""
        if cmd[0] == "busctl":
            out = bus
        elif cmd[-1] == "avahi-daemon":
            out = avahi
        elif cmd[-1] == "systemd-resolved":
            out = resolved
        return subprocess.CompletedProcess(cmd, 0, out, "")

    with (
        patch("shutil.which", side_effect=lambda n: f"/usr/bin/{n}"),
        patch("subprocess.run", side_effect=run),
    ):
        return mdns.detect_mdns()


def test_activatable_avahi_name_is_not_a_running_daemon() -> None:
    bus = "org.freedesktop.Avahi - - - (activatable) - -\n"
    assert _detect(bus, "inactive")["available"] is False


def test_resolved_alone_cannot_serve_uxplay() -> None:
    info = _detect("org.freedesktop.resolve1 1 x\n", "inactive", "active")
    assert info["available"] is False
    assert "avahi-daemon" in str(info["command_suggestion"])


def test_diagnostics_command_prints_the_redacted_rc_file(settings, capsys) -> None:
    from uxplay_gui.__main__ import _print_diagnostics

    paths.CONFIG_DIR.mkdir(parents=True)
    paths.RC_PATH.write_text("n Kitchen\npin 4321\n")
    with patch("uxplay_gui.diagnostics.detect_mdns", side_effect=OSError):
        _print_diagnostics()
    out = capsys.readouterr().out
    assert "n Kitchen" in out and "pin <redacted>" in out and "4321" not in out


def test_dark_desktop_does_not_leave_light_text_on_light_widgets(qapp) -> None:
    from PySide6.QtGui import QColor, QPalette

    from uxplay_gui.ui.qss import apply_qss

    before, sheet = qapp.palette(), qapp.styleSheet()
    dark = QPalette(QColor("#202020"))
    qapp.setPalette(dark)
    try:
        apply_qss(qapp)
        pal = qapp.palette()
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text):
            assert pal.color(role).lightness() < 128
        assert pal.color(QPalette.ColorRole.Base).lightness() > 128
    finally:
        qapp.setStyleSheet(sheet)
        qapp.setPalette(before)
