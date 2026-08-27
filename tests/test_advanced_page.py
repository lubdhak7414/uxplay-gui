"""Tests for the Advanced page (SPEC.md S:4.3-4.5): RawOptionsBox and
AdvancedPage, in both degraded and normal mode.

Needs real Qt widgets (pytest-qt's qtbot / QT_QPA_PLATFORM=offscreen).

Note on visibility under offscreen: a widget that is never shown as part of
a shown top-level window always reports isVisible() is False, regardless of
explicit .hide()/.show() calls (verified by direct experimentation). Use
isHidden() instead, which tracks the explicit call.
"""

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QFormLayout, QGroupBox, QLineEdit

from uxplay_gui import advanced_groups
from uxplay_gui.helpdoc import Arity, OptionSpec
from uxplay_gui.option_model import OptionModel
from uxplay_gui.ui.advanced_page import AdvancedPage, RawOptionsBox

# --- RawOptionsBox ---------------------------------------------------------


def test_raw_box_fresh_is_empty_and_warning_hidden(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    assert box.raw_lines() == ()
    assert box.warning_label.isHidden() is True


def test_raw_box_set_text_round_trips_lines(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.set_text("n Living Room\nvs waylandsink")
    assert box.raw_lines() == ("n Living Room", "vs waylandsink")


def test_raw_box_leading_dash_warns(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("-fs")
    assert box.warning_label.isHidden() is False
    assert "-" in box.warning_label.text()


def test_raw_box_unrecognized_flag_warns(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("totallyunknown value")
    assert box.warning_label.isHidden() is False
    assert "totallyunknown" in box.warning_label.text()


def test_raw_box_known_flag_does_not_warn(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("fs")
    assert box.warning_label.isHidden() is True


def test_raw_box_indented_hash_warns(qtbot) -> None:
    # Real uxplay parser: only line[0] == '#' is a comment; an indented '#'
    # is fatal, so _revalidate flags it too (not a suppressed comment).
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("  # comment")
    assert box.warning_label.isHidden() is False


def test_raw_box_blank_line_no_warning(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("   \n")
    assert box.warning_label.isHidden() is True


def test_raw_box_clearing_text_clears_warning(qtbot) -> None:
    box = RawOptionsBox(frozenset({"n", "vs", "fs"}))
    qtbot.addWidget(box)
    box.edit.setPlainText("-fs")
    assert box.warning_label.isHidden() is False
    box.edit.setPlainText("")
    assert box.warning_label.isHidden() is True


# --- AdvancedPage: degraded mode -------------------------------------------


def test_degraded_mode_flag_set(qtbot) -> None:
    page = AdvancedPage([], OptionModel())
    qtbot.addWidget(page)
    assert page.degraded is True


def test_degraded_mode_raw_box_usable(qtbot) -> None:
    page = AdvancedPage([], OptionModel())
    qtbot.addWidget(page)
    page.raw_box.set_text("vrtp foo")
    assert page.raw_box.raw_lines() == ("vrtp foo",)


def test_degraded_mode_has_no_group_boxes(qtbot) -> None:
    page = AdvancedPage([], OptionModel())
    qtbot.addWidget(page)
    assert page.findChildren(QGroupBox) == []


# --- AdvancedPage: normal mode ----------------------------------------------


def _synthetic_options() -> list[OptionSpec]:
    return [
        OptionSpec("n", "Specify network name", Arity.REQUIRED),
        OptionSpec("nh", 'Do not add "@hostname"', Arity.NONE),
        OptionSpec("pin", "Use a 4-digit pin code", Arity.OPTIONAL),
        OptionSpec("vs", "Select videosink", Arity.REQUIRED),
        OptionSpec("as", "Select audiosink", Arity.REQUIRED),
        OptionSpec("p", "Use TCP/UDP ports", Arity.REQUIRED),
        OptionSpec("fs", "Full-screen mode", Arity.NONE),
        OptionSpec("fps", "Set fps", Arity.REQUIRED),
        OptionSpec("f", "Flip", Arity.ENUM, ("H", "V", "I")),
        OptionSpec("mp4", "Save mp4", Arity.OPTIONAL),
        OptionSpec("h", "Show help", Arity.NONE),
        OptionSpec(
            "mystery-flag-xyz", "Something new upstream added", Arity.REQUIRED
        ),
    ]


def test_normal_mode_flag_set(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    assert page.degraded is False


def test_normal_mode_group_box_titles(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    titles = {box.title() for box in page.findChildren(QGroupBox)}
    assert "Video" in titles
    assert advanced_groups.UNCATEGORIZED in titles
    assert "Recording and diagnostics" in titles
    assert "Network and clients" in titles


def test_normal_mode_excluded_flag_has_no_row(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    for form in page.findChildren(QFormLayout):
        for i in range(form.rowCount()):
            item = form.itemAt(i, QFormLayout.LabelRole)
            if item is not None and item.widget() is not None:
                assert item.widget().text() != "-h"


def test_normal_mode_shared_flag_nh_checkbox_present(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    matches = [
        w
        for w in page.findChildren(QCheckBox)
        if w.toolTip() == 'Do not add "@hostname"'
    ]
    assert len(matches) == 1


def test_normal_mode_uncategorized_flag_widget_in_uncategorized_box(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    boxes = [
        box
        for box in page.findChildren(QGroupBox)
        if box.title() == advanced_groups.UNCATEGORIZED
    ]
    assert len(boxes) == 1
    uncategorized_box = boxes[0]
    matches = [
        w
        for w in uncategorized_box.findChildren(QLineEdit)
        if w.toolTip() == "Something new upstream added"
    ]
    assert len(matches) == 1


def test_normal_mode_known_flags_passed_to_raw_box(qtbot) -> None:
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    # A flag from the synthetic list must not warn as unrecognized.
    page.raw_box.edit.setPlainText("fps 30")
    assert page.raw_box.warning_label.isHidden() is True
    # A flag not in the synthetic list must warn.
    page.raw_box.edit.setPlainText("notarealflag 1")
    assert page.raw_box.warning_label.isHidden() is False


def test_normal_mode_empty_group_absent(qtbot) -> None:
    # The synthetic options list has no Audio-group flags at all.
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    titles = {box.title() for box in page.findChildren(QGroupBox)}
    assert "Audio" not in titles
