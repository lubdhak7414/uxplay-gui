"""A status indicator — distinct from a radio button.

Fix: was a 12px solid gray circle which scanned as a disabled radio.
Now a 16px pill-like dot with an outer ring and offset inner fill so it
reads as status, not selection. Palette-driven, no hardcoded traffic-light
red/green — uses highlight for running, mid with ring for stopped.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from uxplay_gui.classifier import ServerState


class StatusDot(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = ServerState.STOPPED
        self.setFixedSize(16, 16)
        self.setToolTip("Server status")

    def set_state(self, state: ServerState) -> None:
        self._state = state
        # Update tooltip per state
        tips = {
            ServerState.STOPPED: "Stopped — press Start",
            ServerState.STARTING: "Starting…",
            ServerState.RUNNING: "Running — AirPlay ready",
            ServerState.STOPPING: "Stopping…",
            ServerState.FAILED: "Failed — see log",
        }
        self.setToolTip(tips.get(state, state.name))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        # Outer ring (always) + inner fill
        if self._state == ServerState.RUNNING:
            # Vibrant running: blue fill with subtle ring
            fill = pal.highlight().color()
            ring = pal.color(pal.ColorRole.Highlight).darker(110)
            painter.setBrush(fill)
            painter.setPen(ring)
            # Slightly inset to show ring
            painter.drawEllipse(1, 1, 14, 14)
            # Inner highlight dot for depth
            painter.setBrush(pal.color(pal.ColorRole.HighlightedText))
            painter.setPen(pal.color(pal.ColorRole.HighlightedText))
            try:
                painter.setOpacity(0.35)
            except Exception:  # noqa: BLE001, S110
                pass
            painter.drawEllipse(5, 5, 6, 6)
            try:
                painter.setOpacity(1.0)
            except Exception:  # noqa: BLE001, S110
                pass
        elif self._state == ServerState.FAILED:
            # Failed: filled solid + a small "!" mark so it never reads as
            # "just Stopped" at a glance — shape differs, not only color.
            fill = pal.color(pal.ColorRole.Text)
            painter.setBrush(fill)
            painter.setPen(pal.color(pal.ColorRole.Mid).darker(120))
            painter.drawEllipse(1, 1, 14, 14)
            pen = painter.pen()
            pen.setColor(pal.color(pal.ColorRole.Base))
            pen.setWidth(2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(8, 4, 8, 9)
            painter.drawPoint(8, 12)
        else:
            # Stopped / Starting / Stopping — ringed gray, not solid radio
            ring = pal.color(pal.ColorRole.Mid)
            inner = pal.color(pal.ColorRole.Base)
            painter.setBrush(inner)
            painter.setPen(ring)
            painter.drawEllipse(1, 1, 14, 14)
            # Small center dot for stopped
            if self._state == ServerState.STOPPED:
                painter.setBrush(
                    pal.color(pal.ColorRole.Midlight).darker(110)
                    if hasattr(pal, "Midlight")
                    else ring
                )
                painter.setBrush(ring)
                painter.setPen(ring)
                painter.drawEllipse(5, 5, 6, 6)
            else:
                # Starting/Stopping: hollow ring with amber hint via highlight alpha
                painter.setBrush(pal.color(pal.ColorRole.Mid).lighter(120))
                painter.setPen(ring)
                painter.drawEllipse(5, 5, 6, 6)
