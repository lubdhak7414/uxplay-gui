"""The Advanced page (SPEC.md S:4.3-4.5): auto-generated widgets grouped
into five boxes, plus the raw-options pressure-release valve.

Degraded mode (SPEC.md S:9.1): when `helpdoc.run_and_parse` returned []
(fail-safe on an unparseable or implausible `-h`), the caller passes an
empty `options` list here and this page renders only a banner and the raw
box — no auto-generated widgets, because there is nothing to generate them
from. The raw box alone keeps the app fully usable.
"""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from uxplay_gui import advanced_groups, paths
from uxplay_gui.helpdoc import TYPE_HINTS, Arity, OptionSpec
from uxplay_gui.option_model import OptionModel, bind, bind_optional
from uxplay_gui.option_widgets import (
    make_audio_combo,
    make_hostname_checkbox,
    make_name_field,
    make_pin_row,
    make_port_row,
    make_record_row,
    make_video_combo,
)

# These seven are built by option_widgets' shared factories (bound the exact
# same way the Simple page binds them) rather than by the generic
# widget-from-arity dispatch below, so the two pages can never disagree
# about what a value means (PLAN.md S:1.7).
_SHARED_FLAGS = frozenset({"n", "nh", "pin", "vs", "as", "p", "mp4"})

_INT_SPINBOX_RANGE = (0, 999_999)
_GENERIC_LINE_EDIT_MAX_WIDTH = 320


class RawOptionsBox(QWidget):
    """SPEC.md S:4.5 — the pressure-release valve. Warns, never rewrites."""

    def __init__(self, known_flags: frozenset[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        label = QLabel("Extra options (one per line, no leading dash)")
        layout.addWidget(label)

        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("vrtp\nlang fr:es")
        layout.addWidget(self.edit)

        note = QLabel(
            "These lines are appended to the config file exactly as written, after every "
            "option set above."
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        self.warning_label.hide()
        layout.addWidget(self.warning_label)

        self._known_flags = known_flags
        self.edit.textChanged.connect(self._revalidate)

    def raw_lines(self) -> tuple[str, ...]:
        return tuple(self.edit.toPlainText().splitlines())

    def set_text(self, text: str) -> None:
        self.edit.setPlainText(text)

    def _revalidate(self) -> None:
        warnings: list[str] = []
        for i, line in enumerate(self.raw_lines(), start=1):
            if not line.strip():
                continue
            if line[0] != line.lstrip() and line.lstrip().startswith("#"):
                warnings.append(
                    f"line {i}: an indented '#' is not a comment to uxplay's own parser "
                    f"and will be read as an unknown option, which is fatal"
                )
            elif line.startswith("-"):
                warnings.append(f"line {i}: starts with '-' — write options without the dash here")
            else:
                first_token = line.split(" ", 1)[0].strip("'\"")
                if first_token and self._known_flags and first_token not in self._known_flags:
                    warnings.append(f"line {i}: '{first_token}' is not a recognized uxplay option")
        if warnings:
            self.warning_label.setText("\n".join(warnings))
            self.warning_label.setStyleSheet(
                "QLabel { color: #b00020; background: #fdecea; border: 1px solid #f5c6cb; border-radius: 8px; padding: 6px 8px; }"
            )
            self.warning_label.show()
            # Part 2 §4: highlight offending edit in red with tooltip
            self.edit.setStyleSheet(
                "QPlainTextEdit { border: 1px solid #e53935; background: #fff5f5; }"
            )
            self.edit.setToolTip("\n".join(warnings))
        else:
            self.warning_label.hide()
            self.edit.setStyleSheet("")
            self.edit.setToolTip("One flag per line, no leading dash — e.g. vrtp")


def _make_generic_widget(spec: OptionSpec, model: OptionModel) -> QWidget:
    kind = TYPE_HINTS.get(spec.flag)

    if kind == "checkbox" or spec.arity is Arity.NONE:
        checkbox = QCheckBox()
        bind(model, spec.flag, checkbox)
        return checkbox

    if kind == "int_spinbox":
        row = QWidget()
        row_layout = QFormLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        checkbox = QCheckBox()
        spin = QSpinBox()
        spin.setRange(*_INT_SPINBOX_RANGE)
        bind_optional(model, spec.flag, checkbox, spin)
        row_layout.addRow(checkbox, spin)
        return row

    if kind == "enum_combo" or spec.arity is Arity.ENUM:
        combo = QComboBox()
        combo.addItem("")
        for value in spec.enum_values:
            combo.addItem(value)
        bind(model, spec.flag, combo)
        return combo

    if spec.arity is Arity.OPTIONAL:
        row = QWidget()
        row_layout = QFormLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        checkbox = QCheckBox()
        edit = QLineEdit()
        bind_optional(model, spec.flag, checkbox, edit)
        row_layout.addRow(checkbox, edit)
        return row

    edit = QLineEdit()
    edit.setMaximumWidth(_GENERIC_LINE_EDIT_MAX_WIDTH)
    bind(model, spec.flag, edit)
    return edit


def _make_shared_widget(flag: str, model: OptionModel) -> QWidget:
    if flag == "n":
        return make_name_field(model, "")
    if flag == "nh":
        return make_hostname_checkbox(model)
    if flag == "pin":
        checkbox, edit = make_pin_row(model)
        row = QWidget()
        row_layout = QFormLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addRow(checkbox, edit)
        return row
    if flag == "vs":
        return make_video_combo(model)
    if flag == "as":
        return make_audio_combo(model)
    if flag == "p":
        checkbox, spin = make_port_row(model, 35000)
        row = QWidget()
        row_layout = QFormLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.addRow(checkbox, spin)
        return row
    assert flag == "mp4"
    checkbox, edit = make_record_row(model)
    row = QWidget()
    row_layout = QFormLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    row_layout.addRow(checkbox, edit)
    return row


# Human-readable titles for cryptic flags — spec Part 1 §4 self-describing
_FRIENDLY_TITLES = {
    "h265": "Enable H.265 (HEVC) Video Mode",
    "vs": "Video Sink",
    "as": "Audio Sink",
    "nh": "Append Hostname Suffix",
    "pin": "Require PIN",
    "mp4": "Record to File",
    "p": "Fixed Network Port",
    "n": "Server Name",
    "fps": "Target Framerate",
    "vd": "Video Decoder",
    "asock": "Unix Socket",
    "ca": "Audio Codec",
}


def _friendly_label(spec: OptionSpec) -> str:
    base = _FRIENDLY_TITLES.get(spec.flag, spec.flag)
    # Show both primary title and technical flag, e.g. Enable H.265 (-h265)
    if spec.flag in _FRIENDLY_TITLES and spec.flag not in (
        "n",
        "nh",
        "p",
        "pin",
        "mp4",
        "vs",
        "as",
    ):
        return f"{base}  (-{spec.flag})"
    # For simple flags, keep technical suffix for clarity
    if spec.flag not in ("n", "nh"):
        return f"{base}  (-{spec.flag})" if len(spec.flag) <= 4 else base
    return base


def _build_group_boxes(options: list[OptionSpec], model: OptionModel) -> list[QGroupBox]:
    forms: dict[str, QFormLayout] = {}
    boxes: dict[str, QGroupBox] = {}
    for group in advanced_groups.GROUP_ORDER:
        box = QGroupBox(group)
        form = QFormLayout(box)
        # Part 1 §2: use Expanding policy so options viewport isn't squashed to 50px
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        boxes[group] = box
        forms[group] = form

    for spec in options:
        if spec.flag in advanced_groups.EXCLUDED_FLAGS:
            continue
        widget = (
            _make_shared_widget(spec.flag, model)
            if spec.flag in _SHARED_FLAGS
            else (_make_generic_widget(spec, model))
        )
        widget.setToolTip(spec.description)
        group = advanced_groups.group_for(spec.flag)
        forms[group].addRow(_friendly_label(spec), widget)

    return [boxes[group] for group in advanced_groups.GROUP_ORDER if forms[group].rowCount() > 0]


def _form_label_for_field(form: QFormLayout, field: QWidget) -> QWidget | None:
    for row in range(form.rowCount()):
        item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if item and item.widget() is field:
            lab_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            return lab_item.widget() if lab_item else None
    return None


def _set_rows_visible(form: QFormLayout, visible: bool) -> None:
    for row in range(form.rowCount()):
        lab = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
        fld = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if lab:
            lw = lab.widget()
            if lw is not None:
                lw.setVisible(visible)
        if fld:
            fw = fld.widget()
            if fw is not None:
                fw.setVisible(visible)


class AdvancedPage(QWidget):
    def __init__(
        self, options: list[OptionSpec], model: OptionModel, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._options = options
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)

        self.degraded = not options
        # Keep refs for filtering / collapsible
        self._group_boxes: list[QGroupBox] = []
        self._group_forms: list[QFormLayout] = []
        self._row_entries: list[tuple[OptionSpec, QWidget, str]] = []
        self._filter_bar: QWidget | None = None
        self._filter_no_results: QLabel | None = None

        if self.degraded:
            banner = QLabel(
                "Option auto-detection failed, so this page shows only the raw-options box "
                "below. Nothing is broken: paste any uxplay flag there (without the leading "
                "dash) and it still works. Please file an issue with the output of "
                '"Copy diagnostics" attached.'
            )
            banner.setWordWrap(True)
            banner.setStyleSheet("QLabel { padding: 8px; }")
            banner.setObjectName("bannerWidget")
            layout.addWidget(banner)
            self._group_boxes = []
        else:
            # --- Filter bar (Lane B) ---
            try:
                from uxplay_gui.ui.widgets.filter_bar import FilterBar

                self._filter_bar = FilterBar()
                # Debounce 150 ms: collect after typing pause
                self._filter_timer = QTimer(self)
                self._filter_timer.setSingleShot(True)
                self._filter_timer.setInterval(150)
                self._filter_timer.timeout.connect(self._apply_filter)

                def _on_filter_text(txt: str) -> None:
                    # Restart debounce
                    self._filter_timer.stop()
                    self._filter_timer.start()

                self._filter_bar.filterChanged.connect(_on_filter_text)
                layout.addWidget(self._filter_bar)
            except Exception:  # noqa: BLE001
                self._filter_bar = None

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            # No horizontal scrollbar — prevents tiny inner scrollbars / "scrollbar inception"
            from PySide6.QtCore import Qt as _QtSB

            scroll.setHorizontalScrollBarPolicy(_QtSB.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setVerticalScrollBarPolicy(_QtSB.ScrollBarPolicy.ScrollBarAsNeeded)
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(0, 0, 0, 0)

            for box in _build_group_boxes(options, model):
                content_layout.addWidget(box)
                self._group_boxes.append(box)
                # Find form inside box
                form: QFormLayout | None = None
                for child in box.children():
                    if isinstance(child, QFormLayout):
                        form = child
                        break
                if form is not None:
                    self._group_forms.append(form)
                    for row in range(form.rowCount()):
                        label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                        field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                        field = field_item.widget() if field_item else None
                        if field is not None:
                            # Recover flag from label — handles both "-flag" and "Friendly (-flag)"
                            label_text = ""
                            if label_item and label_item.widget():
                                w = label_item.widget()
                                if w is not None:
                                    txt = w.text()  # type: ignore[attr-defined]
                                    # Friendly "Record to File (-mp4)" -> mp4
                                    if "(-" in txt and txt.strip().endswith(")"):
                                        try:
                                            label_text = txt.rsplit("(-", 1)[-1].rstrip(")").strip()
                                        except Exception:
                                            label_text = txt.lstrip("-").strip()
                                    else:
                                        label_text = txt.lstrip("-").strip()
                                        # If still friendly without flag, fallback to tooltip mapping
                                        if label_text not in {s.flag for s in options}:
                                            # Try to match via friendly title mapping
                                            for s in options:
                                                if _friendly_label(s) == txt:
                                                    label_text = s.flag
                                                    break
                                else:
                                    label_text = ""
                            spec = next((s for s in options if s.flag == label_text), None)
                            if spec is not None:
                                self._row_entries.append((spec, field, box.title()))

            # Collapsible: make each QGroupBox checkable (checkbox in title)
            # Persisted via QSettings "group_collapsed/<group>" (bool)
            try:
                settings = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
                for box in self._group_boxes:
                    key = f"group_collapsed/{box.title()}"
                    collapsed = bool(settings.value(key, False))
                    box.setCheckable(True)
                    box.setChecked(not collapsed)

                    # When unchecked, hide rows (checked==expanded)
                    def _make_toggler(b: QGroupBox, k: str) -> object:
                        def _toggle(checked: bool) -> None:
                            # checked means expanded
                            collapsed_now = not checked
                            settings.setValue(k, collapsed_now)
                            # Hide/show field+label for each row in this box's form
                            for child in b.children():
                                if isinstance(child, QFormLayout):
                                    form2 = child
                                    for r in range(form2.rowCount()):
                                        lab = form2.itemAt(r, QFormLayout.ItemRole.LabelRole)
                                        fld = form2.itemAt(r, QFormLayout.ItemRole.FieldRole)
                                        if lab and lab.widget():
                                            lab.widget().setVisible(checked)  # type: ignore[union-attr]
                                        if fld and fld.widget():
                                            fld.widget().setVisible(checked)  # type: ignore[union-attr]
                                    break

                        return _toggle

                    # Initial state
                    was_checked = box.isChecked()
                    # Apply initial visibility based on collapsed
                    for child in box.children():
                        if isinstance(child, QFormLayout):
                            f = child
                            for r in range(f.rowCount()):
                                lab = f.itemAt(r, QFormLayout.ItemRole.LabelRole)
                                fld = f.itemAt(r, QFormLayout.ItemRole.FieldRole)
                                if lab and lab.widget():
                                    lab.widget().setVisible(was_checked)  # type: ignore[union-attr]
                                if fld and fld.widget():
                                    fld.widget().setVisible(was_checked)  # type: ignore[union-attr]
                            break
                    box.toggled.connect(_make_toggler(box, key))
            except Exception:  # noqa: BLE001, S110
                pass

            # No-results placeholder — dashed card with interactive Clear Search (Part 1 §4)
            self._filter_no_results_container = QWidget()
            no_lay = QVBoxLayout(self._filter_no_results_container)
            no_lay.setContentsMargins(0, 8, 0, 8)
            no_lay.setSpacing(8)
            self._filter_no_results = QLabel(
                "⟡  No options match the filter — try a different keyword or clear the search."
            )
            self._filter_no_results.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._filter_no_results.setWordWrap(True)
            self._filter_no_results.setStyleSheet(
                "QLabel { color: palette(text); background: palette(alternate-base); "
                "border: 1px dashed palette(midlight); border-radius: 10px; padding: 18px; font-weight: 500; }"
            )
            no_lay.addWidget(self._filter_no_results)
            self._filter_clear_button = QPushButton("Clear Search")
            self._filter_clear_button.setToolTip("Clear filter and show all options")
            self._filter_clear_button.clicked.connect(
                lambda: (
                    self._filter_bar.edit.clear()
                    if self._filter_bar and hasattr(self._filter_bar, "edit")
                    else None
                )
            )
            # Center button
            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            btn_row.addWidget(self._filter_clear_button)
            btn_row.addStretch(1)
            no_lay.addLayout(btn_row)
            self._filter_no_results_container.hide()
            content_layout.addWidget(self._filter_no_results_container)
            content_layout.addStretch(1)
            scroll.setWidget(content)
            layout.addWidget(scroll, stretch=1)

        known_flags = frozenset(spec.flag for spec in options)
        self.raw_box = RawOptionsBox(known_flags)
        layout.addWidget(self.raw_box)

        # --- Sticky preview bar (Lane B) ---
        self._preview_bar: object | None = None
        try:
            from uxplay_gui.ui.widgets.preview_bar import PreviewBar

            # Effective specs fallback handled inside PreviewBar
            eff_specs = options
            bar = PreviewBar(eff_specs, model, lambda: self.raw_box.raw_lines())
            self._preview_bar = bar
            layout.addWidget(bar)
            # Raw box changes also refresh preview (model already wired inside)
            self.raw_box.edit.textChanged.connect(bar.refresh)
        except Exception:  # noqa: BLE001
            self._preview_bar = None

    def _apply_filter(self) -> None:
        if self._filter_bar is None:
            return
        try:
            # FilterBar exposes edit; else fallback to text()
            query = ""
            fb = self._filter_bar
            if fb is not None and hasattr(fb, "edit"):
                query = getattr(fb, "edit").text().strip().lower()  # noqa: B009
            elif fb is not None and hasattr(fb, "text"):
                query = (
                    fb.text().strip().lower() if callable(fb.text) else str(fb.text).strip().lower()
                )
            # Show all if empty — but respect persisted collapsed state
            if not query:
                try:
                    _s: QSettings | None = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
                except Exception:  # noqa: BLE001
                    _s = None
                for box in self._group_boxes:
                    # Use persisted collapsed value, not current checked (which may have been auto-expanded during filter)
                    if _s is not None:
                        try:
                            collapsed = bool(_s.value(f"group_collapsed/{box.title()}", False))
                            is_expanded = not collapsed
                        except Exception:  # noqa: BLE001
                            is_expanded = box.isChecked() if box.isCheckable() else True
                    else:
                        is_expanded = box.isChecked() if box.isCheckable() else True
                    # Restore checked without triggering persistence (it already reflects persisted)
                    if box.isCheckable() and box.isChecked() != is_expanded:
                        box.blockSignals(True)
                        box.setChecked(is_expanded)
                        box.blockSignals(False)
                    box.setVisible(True)
                    for child in box.children():
                        if isinstance(child, QFormLayout):
                            form = child
                            for r in range(form.rowCount()):
                                lab = form.itemAt(r, QFormLayout.ItemRole.LabelRole)
                                fld = form.itemAt(r, QFormLayout.ItemRole.FieldRole)
                                if lab and lab.widget():
                                    lab.widget().setVisible(is_expanded)  # type: ignore[union-attr]
                                if fld and fld.widget():
                                    fld.widget().setVisible(is_expanded)  # type: ignore[union-attr]
                            break
                # Hide container (both label and Clear button)
                for attr in ("_filter_no_results_container", "_filter_no_results"):
                    w = getattr(self, attr, None)
                    if w is not None:
                        w.hide()
                return

            # Evaluate per-row match: flag, description, group
            visible_any = False
            # Track per-group visible row count
            group_visible: dict[str, int] = {b.title(): 0 for b in self._group_boxes}
            for spec, widget, group in self._row_entries:
                hay = f"{spec.flag} {spec.description} {group}".lower()
                matched = query in hay
                widget.setVisible(matched)
                # label widget visibility
                for box in self._group_boxes:
                    if box.title() != group:
                        continue
                    for child in box.children():
                        if isinstance(child, QFormLayout):
                            for r in range(child.rowCount()):
                                fi = child.itemAt(r, QFormLayout.ItemRole.FieldRole)
                                if fi and fi.widget() is widget:
                                    lab = child.itemAt(r, QFormLayout.ItemRole.LabelRole)
                                    if lab and lab.widget():
                                        lab.widget().setVisible(matched)  # type: ignore[union-attr]
                                    break
                            break
                    break
                if matched:
                    group_visible[group] = group_visible.get(group, 0) + 1
                    visible_any = True
                # If group query itself matches group name, force all rows in that group visible
                if query in group.lower():
                    widget.setVisible(True)
                    for box in self._group_boxes:
                        if box.title() != group:
                            continue
                        for child in box.children():
                            if isinstance(child, QFormLayout):
                                for r in range(child.rowCount()):
                                    fi = child.itemAt(r, QFormLayout.ItemRole.FieldRole)
                                    if fi and fi.widget() is widget:
                                        lab = child.itemAt(r, QFormLayout.ItemRole.LabelRole)
                                        if lab and lab.widget():
                                            lab.widget().setVisible(True)  # type: ignore[union-attr]
                                        break
                                break
                        break
                    group_visible[group] = sum(1 for s, _w, g in self._row_entries if g == group)
                    visible_any = True

            # Hide group boxes with zero visible rows
            for box in self._group_boxes:
                cnt = group_visible.get(box.title(), 0)
                # When filtering, collapsed checkbox state is overridden — show box if any row matches
                if cnt == 0:
                    box.setVisible(False)
                else:
                    box.setVisible(True)
                    # Ensure box is expanded when filter active (so results visible)
                    # Don't persist this auto-expand: block signals so QSettings not overwritten
                    if box.isCheckable() and not box.isChecked():
                        box.blockSignals(True)
                        box.setChecked(True)
                        box.blockSignals(False)

            for attr in ("_filter_no_results_container", "_filter_no_results"):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setVisible(not visible_any)
        except Exception:  # noqa: BLE001, S110
            pass
