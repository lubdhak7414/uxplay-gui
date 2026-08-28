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


def _build_3col_row(spec: OptionSpec, model: OptionModel) -> tuple[QWidget, QWidget]:
    """Declarative 3-col row: Checkbox+Label | Input (fixed) | Flag tag. Sets row property flag for filtering."""
    row = QWidget()
    row.setProperty("flag", spec.flag)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(4, 2, 4, 2)
    lay.setSpacing(12)

    # Column 1: checkbox + label (or just checkbox for booleans)
    # Column 2: input (fixed width) — for booleans it's empty, for others it's the control
    # Column 3: flag tag

    if spec.flag in _SHARED_FLAGS:
        inner = _make_shared_widget(spec.flag, model)
        inner.setToolTip(spec.description)
        try:
            for cb in inner.findChildren(QCheckBox):
                cb.setToolTip(spec.description)
        except Exception:
            pass
        # Shared flags already have correct binding via inner (human-readable, etc.)
        # Just place inner as middle column with flag tag on right
        if spec.arity is Arity.NONE:
            # For NONE, inner is a checkbox — still add flag tag
            lay.addWidget(inner, stretch=0)
            lay.addStretch(1)
        else:
            lay.addWidget(inner, stretch=1)
        flag_lab = QLabel(f"[-{spec.flag}]")
        flag_lab.setStyleSheet(
            "QLabel { color: palette(mid); font-family: monospace; font-size: 8pt; }"
        )
        flag_lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(flag_lab)
        if spec.arity is not Arity.NONE:
            lay.addStretch(0)
        return row, inner

    # Non-shared: use generic but wrap to 3 cols
    kind = TYPE_HINTS.get(spec.flag)
    # Decide if this option needs a checkbox to enable (OPTIONAL or presence-gated)
    needs_toggle = spec.arity is Arity.OPTIONAL or kind in ("int_spinbox",)
    # For NONE booleans, no input column
    if kind == "checkbox" or spec.arity is Arity.NONE:
        cb = QCheckBox(_friendly_label(spec).split("  (-")[0])
        bind(model, spec.flag, cb)
        cb.setToolTip(spec.description)
        lay.addWidget(cb)
        lay.addStretch(1)
        flag_lab = QLabel(f"[-{spec.flag}]")
        flag_lab.setStyleSheet(
            "QLabel { color: palette(mid); font-family: monospace; font-size: 8pt; }"
        )
        flag_lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(flag_lab)
        return row, cb

    # For OPTIONAL / ENUM / REQUIRED with input
    # Create a checkbox to gate the input if OPTIONAL, else just label
    if needs_toggle:
        cb = QCheckBox(_friendly_label(spec).split("  (-")[0])
        # Input widget depends on kind
        if kind == "int_spinbox":
            spin = QSpinBox()
            spin.setRange(*_INT_SPINBOX_RANGE)
            spin.setFixedWidth(140)
            bind_optional(model, spec.flag, cb, spin)
            cb.setToolTip(spec.description)
            spin.setToolTip(spec.description)
            lay.addWidget(cb)
            lay.addWidget(spin)
            input_w = spin
        elif kind == "enum_combo" or spec.arity is Arity.ENUM:
            combo = QComboBox()
            combo.addItem("")
            for v in spec.enum_values:
                combo.addItem(v)
            combo.setFixedWidth(160)
            # For ENUM, input is the combo itself, but it is gated by checkbox if OPTIONAL? For ENUM arity OPTIONAL? Use bind_optional
            if spec.arity is Arity.OPTIONAL:
                bind_optional(model, spec.flag, cb, combo)
            else:
                bind(model, spec.flag, combo)
                # For REQUIRED ENUM, checkbox is just visual — keep enabled
                cb.setChecked(True)
                cb.setEnabled(False)
            lay.addWidget(cb)
            lay.addWidget(combo)
            input_w = combo
        else:  # OPTIONAL string
            edit = QLineEdit()
            edit.setPlaceholderText(spec.flag)
            edit.setFixedWidth(180)
            bind_optional(model, spec.flag, cb, edit)
            cb.setToolTip(spec.description)
            edit.setToolTip(spec.description)
            lay.addWidget(cb)
            lay.addWidget(edit)
            input_w = edit
        lay.addStretch(1)
        flag_lab = QLabel(f"[-{spec.flag}]")
        flag_lab.setStyleSheet(
            "QLabel { color: palette(mid); font-family: monospace; font-size: 8pt; }"
        )
        flag_lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(flag_lab)
        return row, input_w
    else:
        # REQUIRED without toggle — just label + input + flag
        lab = QLabel(_friendly_label(spec).split("  (-")[0])
        lab.setToolTip(spec.description)
        row.setToolTip(spec.description)
        lay.addWidget(lab)
        if kind == "enum_combo" or spec.arity is Arity.ENUM:
            combo = QComboBox()
            combo.addItem("")
            for v in spec.enum_values:
                combo.addItem(v)
            combo.setFixedWidth(160)
            bind(model, spec.flag, combo)
            combo.setToolTip(spec.description)
            lay.addWidget(combo)
            input_w = combo
        elif spec.arity is Arity.REQUIRED:
            edit = QLineEdit()
            edit.setPlaceholderText("value")
            edit.setFixedWidth(180)
            bind(model, spec.flag, edit)
            edit.setToolTip(spec.description)
            lay.addWidget(edit)
            input_w = edit
        else:
            edit = QLineEdit()
            edit.setMaximumWidth(_GENERIC_LINE_EDIT_MAX_WIDTH)
            bind(model, spec.flag, edit)
            lay.addWidget(edit)
            input_w = edit
        lay.addStretch(1)
        flag_lab = QLabel(f"[-{spec.flag}]")
        flag_lab.setStyleSheet(
            "QLabel { color: palette(mid); font-family: monospace; font-size: 8pt; }"
        )
        flag_lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(flag_lab)
        return row, input_w


def _build_group_boxes(options: list[OptionSpec], model: OptionModel) -> list[QGroupBox]:
    # Declarative engine: iterate over options and build 3-col rows per group, using VBox inside each GroupBox
    # This replaces manual QFormLayout placement with a unified schema-driven generator.
    boxes: dict[str, QGroupBox] = {}
    vboxes: dict[str, QVBoxLayout] = {}
    for group in advanced_groups.GROUP_ORDER:
        box = QGroupBox(group)
        vb = QVBoxLayout(box)
        vb.setSpacing(4)
        vb.setContentsMargins(8, 12, 8, 8)
        # Expanding so viewport isn't squashed
        box.setSizePolicy(QVBoxLayout().sizeHint if False else box.sizePolicy())
        boxes[group] = box
        vboxes[group] = vb

    for spec in options:
        if spec.flag in advanced_groups.EXCLUDED_FLAGS:
            continue
        row, _inp = _build_3col_row(spec, model)
        # ToolTip already set inside, but ensure row tooltip for description
        row.setToolTip(spec.description)
        group = advanced_groups.group_for(spec.flag)
        vboxes[group].addWidget(row)

    # Only return groups that have rows
    return [boxes[g] for g in advanced_groups.GROUP_ORDER if vboxes[g].count() > 0]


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
                # New 3-col grid uses QVBoxLayout inside box, not QFormLayout — support both for backward compat
                vbox: QVBoxLayout | None = None
                form: QFormLayout | None = None
                for child in box.children():
                    if isinstance(child, QVBoxLayout):
                        vbox = child
                        break
                    if isinstance(child, QFormLayout):
                        form = child
                        break
                if vbox is not None:
                    # 3-col path: each row is a QWidget with flag stored as property
                    for idx in range(vbox.count()):
                        item = vbox.itemAt(idx)
                        if item is None:
                            continue
                        row_w = item.widget()
                        if row_w is None:
                            continue
                        # Retrieve flag via property or tooltip
                        flag = ""
                        try:
                            flag = str(row_w.property("flag") or "")
                        except Exception:
                            flag = ""
                        if not flag:
                            # Fallback: try to find spec via tooltip or label text inside row
                            tip = row_w.toolTip()
                            for s in options:
                                if (
                                    s.flag in tip
                                    or _friendly_label(s) in tip
                                    or s.description == tip
                                ):
                                    flag = s.flag
                                    break
                        if not flag:
                            # Last resort: check row's children for flag label text
                            for ch in row_w.findChildren(QLabel):
                                txt = ch.text()
                                if "[-" in txt:
                                    try:
                                        flag = txt.split("[-")[-1].split("]")[0].strip("-")
                                    except Exception:
                                        pass
                                    if flag in {s.flag for s in options}:
                                        break
                        spec = next((s for s in options if s.flag == flag), None)
                        if spec is not None:
                            # For 3-col, the input widget is stored as second child or via property "input"
                            # We hide/show the whole row widget for filtering
                            self._row_entries.append((spec, row_w, box.title()))
                elif form is not None:
                    self._group_forms.append(form)
                    for row in range(form.rowCount()):
                        label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
                        field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
                        field = field_item.widget() if field_item else None
                        if field is not None:
                            label_text = ""
                            if label_item and label_item.widget():
                                w = label_item.widget()
                                if w is not None:
                                    txt = w.text()  # type: ignore[attr-defined]
                                    if "(-" in txt and txt.strip().endswith(")"):
                                        try:
                                            label_text = txt.rsplit("(-", 1)[-1].rstrip(")").strip()
                                        except Exception:
                                            label_text = txt.lstrip("-").strip()
                                    else:
                                        label_text = txt.lstrip("-").strip()
                                        if label_text not in {s.flag for s in options}:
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

                    # When unchecked, hide rows (checked==expanded) — supports both FormLayout (legacy) and VBox (new 3-col)
                    def _make_toggler(b: QGroupBox, k: str) -> object:
                        def _toggle(checked: bool) -> None:
                            collapsed_now = not checked
                            settings.setValue(k, collapsed_now)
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
                                elif isinstance(child, QVBoxLayout):
                                    vb = child
                                    for idx in range(vb.count()):
                                        it = vb.itemAt(idx)
                                        if it and it.widget():
                                            it.widget().setVisible(checked)
                                    break

                        return _toggle

                    # Initial state
                    was_checked = box.isChecked()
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
                        elif isinstance(child, QVBoxLayout):
                            vb = child
                            for idx in range(vb.count()):
                                it = vb.itemAt(idx)
                                if it and it.widget():
                                    it.widget().setVisible(was_checked)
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
                    handled = False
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
                            handled = True
                            break
                        elif isinstance(child, QVBoxLayout):
                            vb = child
                            for idx in range(vb.count()):
                                it = vb.itemAt(idx)
                                if it and it.widget():
                                    it.widget().setVisible(is_expanded)
                            handled = True
                            break
                    if not handled:
                        # Fallback: show all row entries for this box
                        for spec, w, grp in self._row_entries:
                            if grp == box.title():
                                w.setVisible(is_expanded)
                # Hide container (both label and Clear button)
                for attr in ("_filter_no_results_container", "_filter_no_results"):
                    w2: QWidget | None = getattr(self, attr, None)  # type: ignore[assignment]
                    if w2 is not None:
                        w2.hide()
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
                w3: QWidget | None = getattr(self, attr, None)  # type: ignore[assignment]
                if w3 is not None:
                    w3.setVisible(not visible_any)
        except Exception:  # noqa: BLE001, S110
            pass
