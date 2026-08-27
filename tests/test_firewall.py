"""Tests for uxplay_gui.firewall — three-state helper + read-only detection."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

from uxplay_gui.firewall import (
    DEFAULT_RANGE_STR,
    MDNS_COMMAND,
    State,
    detect_firewall,
    firewall_commands,
    firewall_summary,
    ports_state,
)

# ---------------------------------------------------------------------------
# ports_state — three states
# ---------------------------------------------------------------------------


def test_ports_state_contiguous() -> None:
    udp = [35000, 35001, 35002]
    tcp = [35000, 35001, 35002]
    assert ports_state(udp, tcp, None) is State.CONTIGUOUS


def test_ports_state_contiguous_from_raw_line() -> None:
    line = "using network ports UDP 35000 35001 35002 TCP 35000 35001 35002"
    assert ports_state(None, None, line) is State.CONTIGUOUS


def test_ports_state_contiguous_string_overload() -> None:
    line = "using network ports UDP 35000 35001 35002 TCP 35000 35001 35002"
    assert ports_state(line) is State.CONTIGUOUS  # type: ignore[call-arg]


def test_ports_state_contiguous_from_dict() -> None:
    d = {"udp": [35000, 35001, 35002], "tcp": [35000, 35001, 35002], "all": [35000, 35001, 35002]}
    assert ports_state(d) is State.CONTIGUOUS  # type: ignore[arg-type]


def test_ports_state_non_contiguous_bare_p() -> None:
    # Measured bare -p legacy ports (PLAN §1.1)
    udp = [7011, 6001, 6000]
    tcp = [7100, 7000, 7001]
    assert ports_state(udp, tcp, None) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_non_contiguous_from_raw_line() -> None:
    line = "using network ports UDP 7011 6001 6000 TCP 7100 7000 7001"
    assert ports_state(None, None, line) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_non_contiguous_mismatched_lengths() -> None:
    udp = [35000, 35001]
    tcp = [35000, 35001, 35002]
    assert ports_state(udp, tcp, None) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_non_contiguous_gap() -> None:
    udp = [35000, 35002]
    tcp = [35000, 35002]
    assert ports_state(udp, tcp, None) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_non_contiguous_differing_sets() -> None:
    # Combined 35000-35003 contiguous but sets differ => discrete
    udp = [35000, 35001, 35002]
    tcp = [35001, 35002, 35003]
    assert ports_state(udp, tcp, None) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_non_contiguous_duplicate() -> None:
    udp = [35000, 35000, 35001]
    tcp = [35000, 35001, 35002]
    assert ports_state(udp, tcp, None) is State.NON_CONTIGUOUS_DISCRETE


def test_ports_state_no_ports_line_none() -> None:
    assert ports_state(None, None, None) is State.NO_PORTS_LINE


def test_ports_state_no_ports_line_empty_lists() -> None:
    assert ports_state([], [], None) is State.NO_PORTS_LINE


def test_ports_state_no_ports_line_unparseable_raw() -> None:
    assert ports_state(None, None, "some unrelated log line") is State.NO_PORTS_LINE


def test_ports_state_dict_all_key() -> None:
    d = {"all": [35000, 35001, 35002]}  # type: ignore[typeddict-item]
    # With only "all" we cannot infer udp/tcp split, should degrade to NO_PORTS_LINE
    # or try to handle? Our impl tries udp/tcp keys first, falls to NO_PORTS_LINE
    assert ports_state(d) is State.NO_PORTS_LINE  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# firewall_commands
# ---------------------------------------------------------------------------


def test_firewall_commands_contiguous_range() -> None:
    cmds = firewall_commands(
        State.CONTIGUOUS, {"udp": [35000, 35001, 35002], "tcp": [35000, 35001, 35002]}
    )
    assert "sudo ufw allow 35000:35002/tcp" in cmds
    assert "sudo ufw allow 35000:35002/udp" in cmds
    assert MDNS_COMMAND in cmds
    assert cmds[-1] == MDNS_COMMAND


def test_firewall_commands_contiguous_custom_range() -> None:
    cmds = firewall_commands(
        State.CONTIGUOUS, {"udp": [40000, 40001, 40002], "tcp": [40000, 40001, 40002]}
    )
    assert "sudo ufw allow 40000:40002/tcp" in cmds
    assert "sudo ufw allow 40000:40002/udp" in cmds


def test_firewall_commands_contiguous_no_ports_falls_to_generic() -> None:
    cmds = firewall_commands(State.CONTIGUOUS, None)
    assert f"sudo ufw allow {DEFAULT_RANGE_STR}/tcp" in cmds
    assert MDNS_COMMAND in cmds


def test_firewall_commands_non_contiguous_discrete_bare_p() -> None:
    udp = [7011, 6001, 6000]
    tcp = [7100, 7000, 7001]
    cmds = firewall_commands(State.NON_CONTIGUOUS_DISCRETE, {"udp": udp, "tcp": tcp})
    # Six discrete + mdns = 7
    assert len(cmds) == 7
    assert "sudo ufw allow 7011/udp" in cmds
    assert "sudo ufw allow 6001/udp" in cmds
    assert "sudo ufw allow 6000/udp" in cmds
    assert "sudo ufw allow 7100/tcp" in cmds
    assert "sudo ufw allow 7000/tcp" in cmds
    assert "sudo ufw allow 7001/tcp" in cmds
    assert MDNS_COMMAND in cmds


def test_firewall_commands_non_contiguous_tuple_input() -> None:
    udp = [7011, 6001, 6000]
    tcp = [7100, 7000, 7001]
    cmds = firewall_commands(State.NON_CONTIGUOUS_DISCRETE, (udp, tcp))
    assert "sudo ufw allow 7011/udp" in cmds
    assert "sudo ufw allow 7100/tcp" in cmds


def test_firewall_commands_no_ports_line_generic() -> None:
    cmds = firewall_commands(State.NO_PORTS_LINE, None)
    assert f"sudo ufw allow {DEFAULT_RANGE_STR}/tcp" in cmds
    assert f"sudo ufw allow {DEFAULT_RANGE_STR}/udp" in cmds
    assert MDNS_COMMAND in cmds


def test_firewall_commands_always_includes_5353() -> None:
    for state in (State.CONTIGUOUS, State.NON_CONTIGUOUS_DISCRETE, State.NO_PORTS_LINE):
        cmds = firewall_commands(
            state, {"udp": [35000, 35001, 35002], "tcp": [35000, 35001, 35002]}
        )
        assert any("5353/udp" in c for c in cmds), f"5353 missing for {state}"
    # Even with empty ports
    assert any("5353/udp" in c for c in firewall_commands(State.CONTIGUOUS, None))
    assert any("5353/udp" in c for c in firewall_commands(State.NON_CONTIGUOUS_DISCRETE, None))


def test_firewall_commands_mdns_appended_once() -> None:
    cmds = firewall_commands(
        State.CONTIGUOUS, {"udp": [35000, 35001, 35002], "tcp": [35000, 35001, 35002]}
    )
    assert cmds.count(MDNS_COMMAND) == 1


# ---------------------------------------------------------------------------
# firewall_summary
# ---------------------------------------------------------------------------


def test_firewall_summary_contiguous() -> None:
    s = firewall_summary(State.CONTIGUOUS)
    assert "exact" in s.lower() or "contiguous" in s.lower()


def test_firewall_summary_non_contiguous() -> None:
    s = firewall_summary(State.NON_CONTIGUOUS_DISCRETE)
    assert "discrete" in s.lower() or "legacy" in s.lower()


def test_firewall_summary_no_ports_line_contains_hint() -> None:
    s = firewall_summary(State.NO_PORTS_LINE)
    assert "35000" in s
    assert "Fixed network port" in s or "tick" in s.lower()


def test_firewall_summary_all_distinct() -> None:
    assert firewall_summary(State.CONTIGUOUS) != firewall_summary(State.NON_CONTIGUOUS_DISCRETE)
    assert firewall_summary(State.CONTIGUOUS) != firewall_summary(State.NO_PORTS_LINE)


# ---------------------------------------------------------------------------
# detect_firewall — read-only, degrades to unknown
# ---------------------------------------------------------------------------


def test_detect_firewall_missing_binaries_unknown() -> None:
    with patch("shutil.which", return_value=None):
        info = detect_firewall()
        assert info["tool"] == "unknown"
        assert info["active"] == "unknown"


def test_detect_firewall_ufw_active() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    class R:
        stdout = "Status: active\n"
        stderr = ""
        returncode = 0

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "ufw"
        assert info["active"] is True


def test_detect_firewall_ufw_inactive() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    class R:
        stdout = "Status: inactive\n"
        stderr = ""
        returncode = 0

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "ufw"
        assert info["active"] is False


def test_detect_firewall_ufw_permission_degrades_unknown() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    class R:
        stdout = ""
        stderr = "WARN: initcaps\nERROR: You need to be root"
        returncode = 1

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "ufw"
        assert info["active"] == "unknown"


def test_detect_firewall_ufw_missing_binary_degrades() -> None:
    # shutil.which says ufw present, but subprocess.run raises FileNotFoundError
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    def fake_run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("No such file")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_firewall()
        # Should not raise, should degrade to unknown for ufw tool
        assert info["tool"] == "ufw"
        assert info["active"] == "unknown"


def test_detect_firewall_firewalld_running() -> None:
    def which(name: str) -> str | None:
        if name == "firewall-cmd":
            return "/usr/bin/firewall-cmd"
        return None

    class R:
        stdout = "running\n"
        stderr = ""
        returncode = 0

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "firewalld"
        assert info["active"] is True


def test_detect_firewall_firewalld_not_running() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/firewall-cmd" if name == "firewall-cmd" else None

    class R:
        stdout = "not running\n"
        stderr = ""
        returncode = 252

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "firewalld"
        assert info["active"] is False


def test_detect_firewall_nft_permission_unknown() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/nft" if name == "nft" else None

    class R:
        stdout = ""
        stderr = "Error: Could not process rule: Operation not permitted"
        returncode = 1

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "nft"
        assert info["active"] == "unknown"
        assert "permission" in str(info["detail"]).lower()


def test_detect_firewall_timeout_degrades_unknown() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    def fake_run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        raise subprocess.TimeoutExpired(cmd=["ufw", "status"], timeout=3)

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_firewall()
        assert info["active"] == "unknown"
        assert info["tool"] == "ufw"


def test_detect_firewall_handles_oserror() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/ufw" if name == "ufw" else None

    def fake_run(*_a: object, **_kw: object) -> subprocess.CompletedProcess[str]:
        raise OSError("permission denied")

    with patch("shutil.which", side_effect=which), patch("subprocess.run", side_effect=fake_run):
        info = detect_firewall()  # must not raise
        assert info["active"] == "unknown"


def test_detect_firewall_nft_success_unknown_active() -> None:
    def which(name: str) -> str | None:
        return "/usr/bin/nft" if name == "nft" else None

    class R:
        stdout = "table inet filter { chain input { type filter hook input priority 0; } }"
        stderr = ""
        returncode = 0

    with patch("shutil.which", side_effect=which), patch("subprocess.run", return_value=R()):
        info = detect_firewall()
        assert info["tool"] == "nft"
        assert info["active"] == "unknown"


def test_firewall_never_imports_qt() -> None:
    # The only reliable check is that the source does not import Qt.
    # ``sys.modules`` will already contain PySide6 due to other tests.
    import pathlib

    src = pathlib.Path("src/uxplay_gui/firewall.py").read_text()
    assert "PySide6" not in src
    assert "from PySide6" not in src
    assert "import Qt" not in src
