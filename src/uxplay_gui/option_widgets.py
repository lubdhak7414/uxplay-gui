"""Shared widget factories for the six flags Simple and Advanced pages both
expose (PLAN.md S:1.7 — "the Advanced page shows the same six simple flags
too, and edits track live in both directions"). Both pages call the same
factory for a given flag, so the two widgets are always bound the same way
to the same `OptionModel` key and can never disagree about what a value
means.
"""

from __future__ import annotations

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSpinBox

from uxplay_gui.option_model import (
    OptionModel,
    bind,
    bind_negated_checkbox,
    bind_optional,
    bind_sink_combo,
)
from uxplay_gui.options import (
    AUDIO_SINK_CANDIDATES,
    NO_AUDIO,
    NO_VIDEO,
    VIDEO_SINK_CANDIDATES,
    available_sinks,
)

PORT_RANGE = (1024, 65533)


def _ranked_video_sinks() -> list[str]:
    """Return ``VIDEO_SINK_CANDIDATES`` filtered to installed sinks and
    ordered by the session heuristic (SPEC.md §3.7).

    Uses ``session.detect_session()`` + ``probe.classify_session`` with the
    real Qt ``platformName()`` plus ``session_type`` / ``has_display`` from
    env, so Wayland prefers ``waylandsink`` and X11 prefers
    ``xvimagesink``. Falls back to plain ``available_sinks`` if Qt is not
    yet available or anything raises.
    """
    try:
        from uxplay_gui.probe import classify_session, rank_videosinks
        from uxplay_gui.session import detect_session

        info = detect_session()
        # platformName requires a live QApplication; fall back to "".
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            platform_name = app.platformName() if app is not None else ""  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            platform_name = ""
        kind = classify_session(
            platform_name=platform_name,
            session_type=info.session_type,
            has_display=info.has_display,
        )
        avail = available_sinks(VIDEO_SINK_CANDIDATES)
        return rank_videosinks(avail, kind)
    except Exception:  # noqa: BLE001
        return available_sinks(VIDEO_SINK_CANDIDATES)


def make_name_field(model: OptionModel, placeholder: str) -> QLineEdit:
    edit = QLineEdit()
    edit.setPlaceholderText(placeholder)
    bind(model, "n", edit)
    return edit


def make_hostname_checkbox(model: OptionModel) -> QCheckBox:
    checkbox = QCheckBox('Add "@hostname"')
    bind_negated_checkbox(model, "nh", checkbox)
    return checkbox


def make_pin_row(model: OptionModel) -> tuple[QCheckBox, QLineEdit]:
    checkbox = QCheckBox("Require a PIN")
    edit = QLineEdit()
    edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]{4}")))
    edit.setMaximumWidth(80)
    bind_optional(model, "pin", checkbox, edit)
    return checkbox, edit


def _seed_sink_default(model: OptionModel, flag: str, combo: QComboBox, none_label: str) -> None:
    """`bind_sink_combo`'s initial sync writes the model's value onto the
    widget, which would otherwise clobber the combo's own sensible default
    (index 0 -- a real sink, since `none_label` is always added last) with
    "no sink" on a fresh model (`model.get(flag) == ""`, indistinguishable
    from "0" once bound). Seed the model from the widget once, before
    binding, so that first sync is a no-op instead of a regression."""
    if model.get(flag) == "":
        current = combo.currentText()
        model.set(flag, "0" if current == none_label else current)


def make_video_combo(model: OptionModel) -> QComboBox:
    combo = QComboBox()
    for sink in _ranked_video_sinks():
        combo.addItem(sink)
    combo.addItem(NO_VIDEO)
    _seed_sink_default(model, "vs", combo, NO_VIDEO)
    bind_sink_combo(model, "vs", combo, NO_VIDEO)
    return combo


def make_audio_combo(model: OptionModel) -> QComboBox:
    combo = QComboBox()
    for sink in available_sinks(AUDIO_SINK_CANDIDATES):
        combo.addItem(sink)
    combo.addItem(NO_AUDIO)
    _seed_sink_default(model, "as", combo, NO_AUDIO)
    bind_sink_combo(model, "as", combo, NO_AUDIO)
    return combo


def make_port_row(model: OptionModel, default_port: int) -> tuple[QCheckBox, QSpinBox]:
    checkbox = QCheckBox("Fixed network port")
    spin = QSpinBox()
    spin.setRange(*PORT_RANGE)
    spin.setValue(default_port)
    bind_optional(model, "p", checkbox, spin)
    return checkbox, spin


def make_record_row(model: OptionModel) -> tuple[QCheckBox, QLineEdit]:
    checkbox = QCheckBox("Record to file")
    edit = QLineEdit()
    edit.setPlaceholderText("uxplay.mp4 (or path)")
    bind_optional(model, "mp4", checkbox, edit)
    return checkbox, edit
