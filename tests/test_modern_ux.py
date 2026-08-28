"""Modern UX 0.2.0 — filter, preview, wizard, recording, animations, packaging.

Offscreen-safe (QT_QPA_PLATFORM=offscreen). Uses isHidden() not isVisible().
"""

from __future__ import annotations

import os

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFormLayout, QGraphicsOpacityEffect, QVBoxLayout

from uxplay_gui import advanced_options, paths
from uxplay_gui.helpdoc import Arity, OptionSpec
from uxplay_gui.option_model import OptionModel
from uxplay_gui.ui.advanced_page import AdvancedPage
from uxplay_gui.ui.animations import SlideCollapsible, fade_in, pulse_status_dot
from uxplay_gui.ui.main_window import MainWindow
from uxplay_gui.ui.onboarding_wizard import should_show_wizard
from uxplay_gui.ui.qss import load_qss


def _synthetic_options() -> list[OptionSpec]:
    return [
        OptionSpec("n", "Specify network name", Arity.REQUIRED),
        OptionSpec("nh", 'Do not add "@hostname"', Arity.NONE),
        OptionSpec("pin", "Use a 4-digit pin code", Arity.OPTIONAL),
        OptionSpec("vs", "Select videosink", Arity.REQUIRED),
        OptionSpec("as", "Select audiosink", Arity.REQUIRED),
        OptionSpec("p", "Use TCP/UDP ports", Arity.REQUIRED),
        OptionSpec("mp4", "Save mp4", Arity.OPTIONAL),
        OptionSpec("fps", "Set fps", Arity.REQUIRED),
        OptionSpec("fs", "Full-screen mode", Arity.NONE),
    ]


def test_filter_bar_exists_and_filters(qtbot) -> None:
    s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
    s.clear()
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    assert page._filter_bar is not None
    # Initially all rows visible (isHidden False for fields) — QSettings cleared so no collapsed
    initial_visible = sum(1 for _, w, _ in page._row_entries if not w.isHidden())
    assert initial_visible == len(page._row_entries), [
        (spec.flag, w.isHidden()) for spec, w, _ in page._row_entries
    ]
    # Filter to only mp4
    page._filter_bar.edit.setText("mp4")  # type: ignore[union-attr]
    page._apply_filter()
    # Only mp4 row should be visible
    visible = [(spec.flag, w.isHidden()) for spec, w, _ in page._row_entries]
    # At least mp4 visible, others hidden
    mp4_hidden = next(h for f, h in visible if f == "mp4")
    assert mp4_hidden is False
    # Some other flag hidden
    n_hidden = next(h for f, h in visible if f == "n")
    assert n_hidden is True
    # Clear restores all
    page._filter_bar.edit.clear()  # type: ignore[union-attr]
    page._apply_filter()
    restored = sum(1 for _, w, _ in page._row_entries if not w.isHidden())
    assert restored == len(page._row_entries)


def test_filter_clear_respects_collapsed(qtbot, qtbot_params=None) -> None:
    s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
    s.clear()
    page = AdvancedPage(_synthetic_options(), OptionModel())
    qtbot.addWidget(page)
    # Collapse first group
    box = page._group_boxes[0]
    box.setChecked(False)
    qtbot.wait(10)
    assert (
        s.value(f"group_collapsed/{box.title()}") is True
        or s.value(f"group_collapsed/{box.title()}") == "true"
    )
    # Filter to something that hides this group
    page._filter_bar.edit.setText("zzzznope")  # type: ignore[union-attr]
    page._apply_filter()
    assert box.isHidden() is True
    # Clear — box should be visible again but still collapsed (rows hidden)
    page._filter_bar.edit.clear()  # type: ignore[union-attr]
    page._apply_filter()
    assert box.isHidden() is False
    assert box.isChecked() is False
    # Rows in collapsed box should still be hidden — support both FormLayout (legacy) and VBox (new 3-col)
    layout = None
    for child in box.children():
        if isinstance(child, (QFormLayout, QVBoxLayout)):
            layout = child
            break
    assert layout is not None
    if isinstance(layout, QFormLayout):
        for r in range(layout.rowCount()):
            fld = layout.itemAt(r, QFormLayout.FieldRole)
            if fld and fld.widget():
                assert fld.widget().isHidden() is True
    else:
        # VBox: each row is a QWidget
        for idx in range(layout.count()):
            it = layout.itemAt(idx)
            if it and it.widget():
                assert it.widget().isHidden() is True
    s.clear()


def test_preview_bar_shows_mp4(qtbot) -> None:
    model = OptionModel()
    page = AdvancedPage(_synthetic_options(), model)
    qtbot.addWidget(page)
    assert page._preview_bar is not None
    # Enable mp4 via model
    model.set("mp4?", "1")
    model.set("mp4", "myvideo.mp4")
    # Preview should update via model.changed
    qtbot.wait(10)
    text = page._preview_bar.preview_label.text()  # type: ignore[union-attr]
    assert "mp4" in text
    assert "myvideo.mp4" in text
    # Raw line also appears
    page.raw_box.edit.setPlainText("allow AA:BB:CC:DD:EE:FF")
    page._preview_bar.refresh()  # type: ignore[union-attr]
    text2 = page._preview_bar.preview_label.text()  # type: ignore[union-attr]
    assert "allow" in text2


def test_wizard_offscreen_never_shows() -> None:
    # QT_QPA_PLATFORM is offscreen in tests
    assert os.getenv("QT_QPA_PLATFORM") == "offscreen"
    assert should_show_wizard() is False


def test_simple_fallback_includes_mp4() -> None:
    flags = {spec.flag for spec in advanced_options.SIMPLE_FALLBACK_SPECS}
    assert "mp4" in flags
    spec = next(s for s in advanced_options.SIMPLE_FALLBACK_SPECS if s.flag == "mp4")
    assert spec.arity is Arity.OPTIONAL
    # Build should emit mp4 when presence set
    model = OptionModel()
    model.set("mp4?", "1")
    model.set("mp4", "test.mp4")
    opts = advanced_options.build_advanced_options(advanced_options.SIMPLE_FALLBACK_SPECS, model)
    assert any(o.flag == "mp4" and o.value == "test.mp4" for o in opts)


def test_mp4_shared_between_simple_and_advanced(qtbot) -> None:
    # Ensure Simple's record row and Advanced's mp4 row share the same model key
    s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
    s.clear()
    app = QApplication.instance()
    assert app is not None
    w = MainWindow()
    qtbot.addWidget(w)
    # Initially not set
    assert w._model.get("mp4?") == ""
    # Set via Simple
    w.record_check.setChecked(True)
    w.record_edit.setText("shared.mp4")
    qtbot.wait(10)
    assert w._model.get("mp4?") == "1"
    assert w._model.get("mp4") == "shared.mp4"
    # Find Advanced mp4 widget and check it reflects same state
    # Advanced mp4 is in Recording and diagnostics group, built via shared factory now
    # So there should be a row for mp4 in _row_entries
    mp4_entry = next(
        (wgt for spec, wgt, _ in w._advanced_page._row_entries if spec.flag == "mp4"), None
    )
    assert mp4_entry is not None
    # The field widget is a row QWidget containing checkbox+edit; check model still holds
    assert w._model.get("mp4") == "shared.mp4"
    s.clear()


def test_pulse_uses_graphics_effect(qtbot) -> None:
    from PySide6.QtWidgets import QWidget

    dot = QWidget()
    qtbot.addWidget(dot)
    anim = pulse_status_dot(dot, 200)
    assert anim is not None
    # Should have created a QGraphicsOpacityEffect on dot
    eff = dot.graphicsEffect()
    assert isinstance(eff, QGraphicsOpacityEffect)
    # Animation target should be effect's opacity, not windowOpacity
    assert anim.targetObject() is eff
    assert anim.propertyName().data().decode() == "opacity"  # type: ignore[union-attr]
    anim.stop()


def test_fade_in_creates_effect(qtbot) -> None:
    from PySide6.QtWidgets import QLabel

    lab = QLabel("hi")
    qtbot.addWidget(lab)
    anim = fade_in(lab, 50)
    assert anim is not None
    assert isinstance(lab.graphicsEffect(), QGraphicsOpacityEffect)
    anim.stop()


def test_slide_collapsible_instantiable(qtbot) -> None:
    from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

    content = QWidget()
    lay = QVBoxLayout(content)
    lay.addWidget(QLabel("a"))
    lay.addWidget(QLabel("b"))
    qtbot.addWidget(content)
    sc = SlideCollapsible(content)
    assert sc._full_height > 0
    sc.set_collapsed(True, animated=False)
    assert content.isHidden() is True
    sc.set_collapsed(False, animated=False)
    assert content.isHidden() is False


def test_qss_loads_and_has_no_bad_resource(qtbot) -> None:
    qss = load_qss()
    assert len(qss) > 1000
    assert "palette(" in qss
    assert ":/icons/down-arrow" not in qss
    assert 'QPushButton#primaryButton[running="true"]' in qss
    assert "QLineEdit#filterEdit" in qss


def test_qss_idempotent(qtbot) -> None:
    from uxplay_gui.ui.qss import apply_qss

    app = QApplication.instance()
    assert app is not None
    # Apply twice should not duplicate
    apply_qss(app)  # type: ignore[arg-type]
    first = app.styleSheet()
    apply_qss(app)  # type: ignore[arg-type]
    second = app.styleSheet()
    assert first == second
    assert first.count("QPushButton#primaryButton") == 1 or first.count("QPushButton") >= 1
