"""A status dot painted from palette colors, never a hardcoded green/red.

SPEC.md S:3.3 — the one styling exception worth having, so it stays
readable on a dark theme the author never saw.
"""

from __future__ import annotations

from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from uxplay_gui.classifier import ServerState

_ROLE_BY_STATE = {
    ServerState.STOPPED: "mid",
    ServerState.STARTING: "mid",
    ServerState.RUNNING: "highlight",
    ServerState.STOPPING: "mid",
    ServerState.FAILED: "failed",
}


class StatusDot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = ServerState.STOPPED
        self.setFixedSize(14, 14)

    def set_state(self, state: ServerState) -> None:
        self._state = state
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        role = _ROLE_BY_STATE[self._state]
        palette = self.palette()
        if role == "failed":
            color = palette.color(palette.ColorRole.Text)
            painter.setBrush(color)
            painter.setPen(color)
        elif role == "highlight":
            painter.setBrush(palette.highlight())
            painter.setPen(palette.color(palette.ColorRole.Highlight))
        else:
            painter.setBrush(palette.mid())
            painter.setPen(palette.color(palette.ColorRole.Mid))
        painter.drawEllipse(1, 1, 12, 12)
