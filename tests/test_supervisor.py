"""pytest-qt test for supervisor.Supervisor.

Uses a fake `uxplay` shell script (tests/fixtures/fake_uxplay.sh) instead of
the real binary, run the same way the app runs the real one (`stdbuf -oL`),
which incidentally exercises the stdbuf-buffering decision too.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from uxplay_gui.supervisor import Supervisor, find_stale_uxplay_pid, pidfile_path

FAKE_UXPLAY = str(Path(__file__).parent / "fixtures" / "fake_uxplay.sh")
STDBUF_BIN = shutil.which("stdbuf")

pytestmark = pytest.mark.skipif(STDBUF_BIN is None, reason="stdbuf not installed")


def test_reaches_running_and_stops(qtbot, tmp_path: Path) -> None:
    sup = Supervisor(FAKE_UXPLAY, STDBUF_BIN)
    lines: list[str] = []
    sup.lineReceived.connect(lines.append)

    with qtbot.waitSignal(sup.lineReceived, timeout=2000):
        sup.start(str(tmp_path / "rc.txt"))

    def initialized() -> bool:
        return any("Initialized server socket(s)" in ln for ln in lines)

    qtbot.waitUntil(initialized, timeout=2000)
    assert sup.is_running()

    with qtbot.waitSignal(sup.finished, timeout=5000):
        sup.stop()
    assert not sup.is_running()


def test_first_line_arrives_within_two_seconds(qtbot, tmp_path: Path) -> None:
    """Guards the stdbuf -oL decision (PLAN.md S:1.12 / S:9.3): if UxPlay ever
    starts fully buffering stdout again, this is what notices."""
    sup = Supervisor(FAKE_UXPLAY, STDBUF_BIN)
    with qtbot.waitSignal(sup.lineReceived, timeout=2000) as blocker:
        sup.start(str(tmp_path / "rc.txt"))
    assert blocker.signal_triggered
    sup.stop()


def test_find_stale_uxplay_pid_ignores_wrong_comm(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    pidfile_path().write_text("1")  # pid 1 is never uxplay in a test sandbox
    assert find_stale_uxplay_pid() is None


def test_find_stale_uxplay_pid_missing_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert find_stale_uxplay_pid() is None


def test_drain_keeps_multibyte_character_split_across_reads(qtbot, monkeypatch):
    from PySide6.QtCore import QByteArray

    from uxplay_gui.supervisor import Supervisor

    supervisor = Supervisor("uxplay", "stdbuf")
    lines: list[str] = []
    supervisor.lineReceived.connect(lines.append)
    data = "Sam\u2019s iPhone\n".encode()
    chunks = iter([data[:4], data[4:]])
    monkeypatch.setattr(
        supervisor._proc, "readAllStandardOutput", lambda: QByteArray(next(chunks))
    )
    supervisor._drain()
    supervisor._drain()
    assert lines == ["Sam\u2019s iPhone"]
