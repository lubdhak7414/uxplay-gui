"""Tests for uxplay_gui.option_model — the one-flag-one-owner binding.

Needs real Qt widgets (pytest-qt's qtbot / QT_QPA_PLATFORM=offscreen),
unlike helpdoc/rcfile/probe/classifier which stay Qt-free.
"""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSpinBox

from uxplay_gui.option_model import OptionModel, bind


def test_get_default_and_set_emits_changed() -> None:
    model = OptionModel()
    assert model.get("n") == ""
    assert model.get("n", "fallback") == "fallback"

    seen = []
    model.changed.connect(seen.append)
    model.set("n", "Living Room")
    assert model.get("n") == "Living Room"
    assert seen == ["n"]


def test_set_same_value_does_not_emit_changed() -> None:
    model = OptionModel()
    model.set("n", "x")
    seen = []
    model.changed.connect(seen.append)
    model.set("n", "x")
    assert seen == []


def test_as_dict_returns_a_copy() -> None:
    model = OptionModel()
    model.set("n", "x")
    d = model.as_dict()
    d["n"] = "mutated"
    assert model.get("n") == "x"


def test_bind_line_edit_widget_to_model(qtbot) -> None:
    model = OptionModel()
    model.set("n", "initial")
    edit = QLineEdit()
    bind(model, "n", edit)
    assert edit.text() == "initial"  # picks up existing model value on bind

    edit.setText("from widget")
    assert model.get("n") == "from widget"

    model.set("n", "from model")
    assert edit.text() == "from model"


def test_bind_line_edit_two_widgets_stay_in_sync(qtbot) -> None:
    model = OptionModel()
    a = QLineEdit()
    b = QLineEdit()
    bind(model, "n", a)
    bind(model, "n", b)

    a.setText("hello")
    assert b.text() == "hello"

    b.setText("world")
    assert a.text() == "world"


def test_bind_checkbox(qtbot) -> None:
    model = OptionModel()
    checkbox = QCheckBox()
    bind(model, "nh", checkbox)
    assert model.get("nh") == ""

    checkbox.setChecked(True)
    assert model.get("nh") == "1"

    model.set("nh", "")
    assert checkbox.isChecked() is False


def test_bind_combo_box(qtbot) -> None:
    model = OptionModel()
    combo = QComboBox()
    combo.addItems(["autovideosink", "waylandsink", "glimagesink"])
    bind(model, "vs", combo)

    combo.setCurrentText("waylandsink")
    assert model.get("vs") == "waylandsink"

    model.set("vs", "glimagesink")
    assert combo.currentText() == "glimagesink"


def test_bind_spin_box(qtbot) -> None:
    model = OptionModel()
    spin = QSpinBox()
    spin.setRange(1024, 65533)
    bind(model, "p", spin)

    spin.setValue(35000)
    assert model.get("p") == "35000"

    model.set("p", "40000")
    assert spin.value() == 40000


def test_bind_unsupported_widget_type_raises(qtbot) -> None:
    from PySide6.QtWidgets import QLabel

    model = OptionModel()
    label = QLabel()
    try:
        bind(model, "x", label)
        raised = False
    except TypeError:
        raised = True
    assert raised


def test_bind_picks_up_pre_existing_model_value_without_a_spurious_reemit(qtbot) -> None:
    # Binding a fresh widget to a flag that already has a value must not
    # itself trigger another `changed` emission (that would be a
    # re-entrancy bug in the initial sync, not just the live wiring).
    model = OptionModel()
    model.set("n", "preset")
    seen = []
    model.changed.connect(seen.append)
    edit = QLineEdit()
    bind(model, "n", edit)
    assert edit.text() == "preset"
    assert seen == []
