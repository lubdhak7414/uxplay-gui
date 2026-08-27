"""Palette-native animations: QPropertyAnimation only, 150-200 ms.

Reused by Lane B (collapsible groups) and Lane D (card fade), and by the
status dot pulse. No QML, no blocking, offscreen-safe (animations are
started only when the widget is not hidden-offscreen in tests).
"""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget


def _ease() -> QEasingCurve:
    c = QEasingCurve(QEasingCurve.Type.OutCubic)
    return c


def fade_in(widget: QWidget, duration: int = 180) -> QPropertyAnimation | None:
    """Fade *widget* from 0→1 opacity over *duration*ms. Returns animation (auto-started).

    Offscreen-safe: if widget is explicitly hidden, still starts but caller may skip.
    The effect is parented to widget so it is GC'd with it.
    """
    try:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(max(0, duration))
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(_ease())
        anim.start()
        # Clean up after finish: keep effect but at 1.0; animation self-deletes on widget
        return anim
    except Exception:  # noqa: BLE001
        return None


def pulse_status_dot(dot: QWidget, duration: int = 900) -> QPropertyAnimation | None:
    """Subtle pulse for the running status dot. Uses QGraphicsOpacityEffect.

    We cannot scale the ellipse geometry cheaply, so we pulse opacity 1→0.58→1.
    Loop count is infinite; caller stores the returned animation and stops it on state change.
    Offscreen-safe: falls back to no-op if effects are unsupported.
    """
    try:
        effect = dot.graphicsEffect()
        if not isinstance(effect, QGraphicsOpacityEffect):
            effect = QGraphicsOpacityEffect(dot)
            dot.setGraphicsEffect(effect)
        effect.setOpacity(1.0)
        anim = QPropertyAnimation(effect, b"opacity", dot)
        anim.setDuration(max(100, duration))
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.5, 0.58)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve(QEasingCurve.Type.InOutSine))
        anim.setLoopCount(-1)
        anim.start()
        return anim
    except Exception:  # noqa: BLE001
        return None


class SlideCollapsible:
    """Helper for QGroupBox / card collapsible. Animates maxHeight 0↔full.

    Use: sc = SlideCollapsible(group_box_content_widget); sc.toggle(collapsed: bool)
    The *content* widget is the inner widget that holds the form; the outer QGroupBox
    stays visible (title + toggle) while inner height animates.
    """

    def __init__(self, content: QWidget) -> None:
        self._content = content
        self._anim: QPropertyAnimation | None = None
        # Store the natural height after first show; QScrollArea may report 0 before polish
        self._full_height = content.sizeHint().height() or content.maximumHeight() or 240
        if self._full_height < 24:
            self._full_height = 240
        # Keep range sensible for HiDPI
        self._full_height = min(self._full_height, 900)

    def set_collapsed(self, collapsed: bool, *, animated: bool = True) -> None:
        if not animated:
            if collapsed:
                self._content.setMaximumHeight(0)
                self._content.setVisible(False)
            else:
                self._content.setMaximumHeight(self._full_height)
                self._content.setVisible(True)
            return
        try:
            # Ensure visible before animating out→in
            if not collapsed:
                self._content.setVisible(True)
            start = self._content.height()
            # For collapsed→expanded we need target = full; for expanded→collapsed target 0.
            # If content currently hidden, height() is 0, full_height is stored.
            end = 0 if collapsed else self._full_height
            # Refresh full if expanding and widget grew
            if not collapsed:
                hint = self._content.sizeHint().height()
                if hint and hint > self._full_height:
                    self._full_height = min(hint, 900)
                    end = self._full_height
            self._content.setMaximumHeight(max(start, end))
            anim = QPropertyAnimation(self._content, b"maximumHeight", self._content)
            anim.setDuration(170)
            anim.setStartValue(start)
            anim.setEndValue(end)
            anim.setEasingCurve(_ease())
            if collapsed:

                def _hide() -> None:
                    self._content.setVisible(False)

                anim.finished.connect(_hide)
            anim.start()
            self._anim = anim
        except Exception:  # noqa: BLE001
            # Fallback immediate
            self._content.setVisible(not collapsed)
            self._content.setMaximumHeight(0 if collapsed else self._full_height)


def height_animation(
    widget: QWidget, start_h: int, end_h: int, duration: int = 170
) -> QPropertyAnimation | None:
    try:
        anim = QPropertyAnimation(widget, b"maximumHeight", widget)
        anim.setDuration(duration)
        anim.setStartValue(start_h)
        anim.setEndValue(end_h)
        anim.setEasingCurve(_ease())
        anim.start()
        return anim
    except Exception:  # noqa: BLE001
        return None
