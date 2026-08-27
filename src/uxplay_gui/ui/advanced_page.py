"""The Advanced page (SPEC.md S:4.3-4.5): auto-generated widgets grouped
into five boxes, plus the raw-options pressure-release valve.

Degraded mode (SPEC.md S:9.1): when `helpdoc.run_and_parse` returned []
(fail-safe on an unparseable or implausible `-h`), the caller passes an
empty `options` list here and this page renders only a banner and the raw
box — no auto-generated widgets, because there is nothing to generate them
from. The raw box alone keeps the app fully usable.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from uxplay_gui import advanced_groups
from uxplay_gui.helpdoc import TYPE_HINTS, Arity, OptionSpec
from uxplay_gui.option_model import OptionModel, bind, bind_optional
from uxplay_gui.option_widgets import (
    make_audio_combo,
    make_hostname_checkbox,
    make_name_field,
    make_pin_row,
    make_port_row,
    make_video_combo,
)

# These six are built by option_widgets' shared factories (bound the exact
# same way the Simple page binds them) rather than by the generic
# widget-from-arity dispatch below, so the two pages can never disagree
# about what a value means (PLAN.md S:1.7).
_SHARED_FLAGS = frozenset({"n", "nh", "pin", "vs", "as", "p"})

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
            self.warning_label.show()
        else:
            self.warning_label.hide()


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
    assert flag == "p"
    checkbox, spin = make_port_row(model, 35000)
    row = QWidget()
    row_layout = QFormLayout(row)
    row_layout.setContentsMargins(0, 0, 0, 0)
    row_layout.addRow(checkbox, spin)
    return row


def _build_group_boxes(options: list[OptionSpec], model: OptionModel) -> list[QGroupBox]:
    forms: dict[str, QFormLayout] = {}
    boxes: dict[str, QGroupBox] = {}
    for group in advanced_groups.GROUP_ORDER:
        box = QGroupBox(group)
        form = QFormLayout(box)
        boxes[group] = box
        forms[group] = form

    for spec in options:
        if spec.flag in advanced_groups.EXCLUDED_FLAGS:
            continue
        widget = _make_shared_widget(spec.flag, model) if spec.flag in _SHARED_FLAGS else (
            _make_generic_widget(spec, model)
        )
        widget.setToolTip(spec.description)
        group = advanced_groups.group_for(spec.flag)
        forms[group].addRow(f"-{spec.flag}", widget)

    return [boxes[group] for group in advanced_groups.GROUP_ORDER if forms[group].rowCount() > 0]


class AdvancedPage(QWidget):
    def __init__(
        self, options: list[OptionSpec], model: OptionModel, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)

        self.degraded = not options
        if self.degraded:
            banner = QLabel(
                "Option auto-detection failed, so this page shows only the raw-options box "
                "below. Nothing is broken: paste any uxplay flag there (without the leading "
                "dash) and it still works. Please file an issue with the output of "
                "\"Copy diagnostics\" attached."
            )
            banner.setWordWrap(True)
            banner.setStyleSheet("QLabel { padding: 8px; }")
            layout.addWidget(banner)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            content = QWidget()
            content_layout = QVBoxLayout(content)
            for box in _build_group_boxes(options, model):
                content_layout.addWidget(box)
            content_layout.addStretch(1)
            scroll.setWidget(content)
            layout.addWidget(scroll, stretch=1)

        known_flags = frozenset(spec.flag for spec in options)
        self.raw_box = RawOptionsBox(known_flags)
        layout.addWidget(self.raw_box)
