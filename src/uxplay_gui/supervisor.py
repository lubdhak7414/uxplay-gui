"""Process lifecycle for the supervised `uxplay` child.

This is the one module in the project allowed to import Qt outside `ui/` —
it wraps QProcess directly (SPEC.md S:2.5). Everything it decides about
*what a line means* is delegated to classifier.py, which stays Qt-free.
"""

from __future__ import annotations

import os
import shutil
import signal
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, Signal

UXPLAY_BIN_NAME = "uxplay"
STDBUF_BIN_NAME = "stdbuf"
TERMINATE_TIMEOUT_MS = 3000


def find_uxplay_bin() -> str | None:
    return shutil.which(UXPLAY_BIN_NAME)


def find_stdbuf_bin() -> str | None:
    return shutil.which(STDBUF_BIN_NAME)


def _runtime_dir() -> Path:
    raw = os.environ.get("XDG_RUNTIME_DIR")
    return Path(raw) if raw else Path("/tmp")


def pidfile_path() -> Path:
    return _runtime_dir() / "uxplay-gui.pid"


def find_stale_uxplay_pid() -> int | None:
    """Return a stale child pid left behind by a killed GUI, or None.

    QProcess.setChildProcessModifier does not exist in PySide6, so there is
    no PR_SET_PDEATHSIG available (PLAN.md S:1.12/2.2) — a SIGKILLed GUI
    leaves `uxplay` running and holding its ports. This is how the next
    launch notices.
    """
    path = pidfile_path()
    if not path.exists():
        return None
    try:
        pid = int(path.read_text().strip())
    except ValueError, OSError:
        return None
    comm_path = Path(f"/proc/{pid}/comm")
    try:
        comm = comm_path.read_text().strip()
    except OSError:
        return None
    if comm != UXPLAY_BIN_NAME:
        return None
    return pid


def _wait_until_gone(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        try:
            # The state follows the ")" closing the command name; Z has released its ports.
            if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] in ("Z", "X"):
                return True
        except OSError:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def terminate_and_wait(pid: int, timeout: float = TERMINATE_TIMEOUT_MS / 1000) -> None:
    """Stop *pid* and return once it has exited, using SIGKILL after *timeout*."""
    os.kill(pid, signal.SIGTERM)
    if not _wait_until_gone(pid, timeout):
        os.kill(pid, signal.SIGKILL)
        _wait_until_gone(pid, 1.0)


def write_pidfile(pid: int) -> None:
    pidfile_path().write_text(str(pid))


def remove_pidfile() -> None:
    pidfile_path().unlink(missing_ok=True)


class Supervisor(QObject):
    """Owns the one supervised `uxplay` QProcess."""

    lineReceived = Signal(str)
    finished = Signal()
    startFailed = Signal(str)

    def __init__(self, uxplay_bin: str, stdbuf_bin: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._uxplay_bin = uxplay_bin
        self._stdbuf_bin = stdbuf_bin
        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        # Inherit the full system environment (XDG_RUNTIME_DIR, WAYLAND_DISPLAY, DISPLAY, GST_* etc.)
        # QProcess starts with an empty environment by default; systemEnvironment() copies the parent's env.
        from PySide6.QtCore import QProcessEnvironment

        env = QProcessEnvironment.systemEnvironment()
        env.insert("UXPLAYRC", "")
        self._proc.setProcessEnvironment(env)
        self._proc.readyReadStandardOutput.connect(self._drain)
        self._proc.started.connect(self._on_started)
        self._proc.finished.connect(self._on_finished)
        self._proc.errorOccurred.connect(self._on_error)
        self._buffer = b""

    def _on_started(self) -> None:
        write_pidfile(self.pid())

    def start(self, rc_path: str) -> None:
        self._proc.setProgram(self._stdbuf_bin)
        self._proc.setArguments(["-oL", self._uxplay_bin, "-rc", rc_path])
        self._proc.start()

    def stop(self) -> None:
        if self._proc.state() == QProcess.ProcessState.NotRunning:
            return
        self._proc.terminate()
        if not self._proc.waitForFinished(TERMINATE_TIMEOUT_MS):
            self._proc.kill()
            self._proc.waitForFinished(TERMINATE_TIMEOUT_MS)

    def is_running(self) -> bool:
        return self._proc.state() != QProcess.ProcessState.NotRunning

    def pid(self) -> int:
        return int(self._proc.processId())

    def _drain(self) -> None:
        # Split before decoding: a read can end in the middle of a UTF-8
        # character (device names such as "Sam’s iPhone").
        self._buffer += bytes(self._proc.readAllStandardOutput().data())
        while b"\n" in self._buffer:
            line, self._buffer = self._buffer.split(b"\n", 1)
            self.lineReceived.emit(line.decode("utf-8", errors="replace"))

    def _on_finished(self) -> None:
        if self._buffer:
            self.lineReceived.emit(self._buffer.decode("utf-8", errors="replace"))
            self._buffer = b""
        remove_pidfile()
        self.finished.emit()

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.startFailed.emit(f"Could not start {self._stdbuf_bin!r} / {self._uxplay_bin!r}")
