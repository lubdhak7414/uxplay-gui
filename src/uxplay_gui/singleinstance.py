"""Single-instance guard: QLockFile plus a QLocalServer ping-to-raise.

PLAN.md S:2.1 — two windows means two `uxplay` processes, a port collision,
and duplicate mDNS names. `.desktop`'s `SingleMainWindow` does not prevent
this; it only governs window grouping.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SOCKET_NAME = "uxplay-gui"
RAISE_MESSAGE = b"raise"


def _runtime_dir() -> Path:
    raw = os.environ.get("XDG_RUNTIME_DIR")
    return Path(raw) if raw else Path("/tmp")


def lock_file_path() -> Path:
    return _runtime_dir() / "uxplay-gui.lock"


class SingleInstanceGuard(QObject):
    """Holds the lock and either serves raise-pings or sends one."""

    raiseRequested = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = QLockFile(str(lock_file_path()))
        self._lock.setStaleLockTime(0)
        self._server: QLocalServer | None = None

    def try_acquire(self) -> bool:
        """Return True if this process becomes the owning instance."""
        if not self._lock.tryLock(100):
            return False
        QLocalServer.removeServer(SOCKET_NAME)
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        self._server.listen(SOCKET_NAME)
        return True

    def ping_existing(self) -> None:
        """Ask the owning instance to raise its window. Call after
        try_acquire() returns False."""
        socket = QLocalSocket()
        socket.connectToServer(SOCKET_NAME)
        if socket.waitForConnected(200):
            socket.write(RAISE_MESSAGE)
            socket.flush()
            socket.waitForBytesWritten(200)
            socket.disconnectFromServer()

    def _on_new_connection(self) -> None:
        assert self._server is not None
        conn = self._server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda: self._handle_data(conn))

    def _handle_data(self, conn: QLocalSocket) -> None:
        data = bytes(conn.readAll().data())
        if data == RAISE_MESSAGE:
            self.raiseRequested.emit()
