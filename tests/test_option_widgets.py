"""Tests for uxplay_gui.option_widgets — the shared factories both the
Simple and Advanced pages bind through the same OptionModel key (PLAN.md
S:1.7)."""

from __future__ import annotations

from uxplay_gui.option_model import OptionModel
from uxplay_gui.option_widgets import (
    make_audio_combo,
    make_hostname_checkbox,
    make_name_field,
    make_pin_row,
    make_port_row,
    make_video_combo,
)
from uxplay_gui.options import (
    AUDIO_SINK_CANDIDATES,
    NO_AUDIO,
    NO_VIDEO,
    VIDEO_SINK_CANDIDATES,
    available_sinks,
)


def test_make_name_field(qtbot) -> None:
    model = OptionModel()
    edit = make_name_field(model, "placeholder text")
    assert edit.placeholderText() == "placeholder text"

    edit.setText("Living Room")
    assert model.get("n") == "Living Room"

    model.set("n", "from model")
    assert edit.text() == "from model"


def test_make_hostname_checkbox_defaults_checked(qtbot) -> None:
    model = OptionModel()
    checkbox = make_hostname_checkbox(model)
    assert checkbox.isChecked() is True

    checkbox.setChecked(False)
    assert model.get("nh") == "1"

    checkbox.setChecked(True)
    assert model.get("nh") == ""

    model.set("nh", "1")
    assert checkbox.isChecked() is False

    model.set("nh", "")
    assert checkbox.isChecked() is True


def test_make_pin_row(qtbot) -> None:
    model = OptionModel()
    checkbox, edit = make_pin_row(model)
    assert checkbox.isChecked() is False
    assert edit.isEnabled() is False

    checkbox.setChecked(True)
    assert model.get("pin?") == "1"
    assert edit.isEnabled() is True

    edit.setText("1234")
    assert model.get("pin") == "1234"

    checkbox.setChecked(False)
    assert model.get("pin?") == ""
    assert edit.isEnabled() is False
    # bind_optional wires the checkbox and value widget independently, with
    # no clearing step, so the typed value survives unchecking.
    assert model.get("pin") == "1234"


def test_make_video_combo(qtbot) -> None:
    model = OptionModel()
    combo = make_video_combo(model)
    assert combo.findText(NO_VIDEO) >= 0
    # combo is constructed with NO_VIDEO already selected (empty model value).

    sinks = available_sinks(VIDEO_SINK_CANDIDATES)
    if sinks:
        # Human-readable display: find via data, not text
        idx = combo.findData(sinks[0])
        if idx < 0:
            idx = combo.findText(sinks[0])
        assert idx >= 0
        combo.setCurrentIndex(idx)
        assert model.get("vs") == sinks[0]

        idx_no = combo.findText(NO_VIDEO)
        if idx_no < 0:
            idx_no = combo.findData("0")
        combo.setCurrentIndex(idx_no)
        assert model.get("vs") == "0"

        model.set("vs", sinks[0])
        # Human display: currentText is "Wayland Display (waylandsink)" — check data or contains
        assert combo.currentData() == sinks[0] or sinks[0] in combo.currentText()

    model.set("vs", "0")
    assert combo.currentText() == NO_VIDEO or combo.currentData() == "0"


def test_make_audio_combo(qtbot) -> None:
    model = OptionModel()
    combo = make_audio_combo(model)
    assert combo.findText(NO_AUDIO) >= 0

    sinks = available_sinks(AUDIO_SINK_CANDIDATES)
    if sinks:
        idx = combo.findData(sinks[0])
        if idx < 0:
            idx = combo.findText(sinks[0])
        assert idx >= 0
        combo.setCurrentIndex(idx)
        assert model.get("as") == sinks[0]

        idx_no = combo.findText(NO_AUDIO)
        if idx_no < 0:
            idx_no = combo.findData("0")
        combo.setCurrentIndex(idx_no)
        assert model.get("as") == "0"

        model.set("as", sinks[0])
        assert combo.currentData() == sinks[0] or sinks[0] in combo.currentText()

    model.set("as", "0")
    assert combo.currentText() == NO_AUDIO or combo.currentData() == "0"


def test_make_port_row(qtbot) -> None:
    model = OptionModel()
    checkbox, spin = make_port_row(model, 35000)
    assert spin.value() == 35000
    assert spin.isEnabled() is False

    checkbox.setChecked(True)
    assert model.get("p?") == "1"
    assert spin.isEnabled() is True

    spin.setValue(40000)
    assert model.get("p") == "40000"

    checkbox.setChecked(False)
    assert model.get("p?") == ""
