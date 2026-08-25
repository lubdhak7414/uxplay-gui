"""OptionModel: the single source of truth for flag -> value state.

PLAN.md S:1.7 — one flag, one owner. A single `dict[flag, value]` with a
change signal; Simple-page and Advanced-page widgets are both *views* onto
the same key, wired through one `bind()` helper that connects both
directions and guards re-entrancy, so no flag is ever owned by a page.

This module does import Qt (Signal, widget adapters) — it's not one of
the four modules the project keeps Qt-free (helpdoc, rcfile, probe, the
stdout classifier).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSpinBox, QWidget


class OptionModel(QObject):
    """dict[flag, value] with a change signal. Values are always strings —
    the rc-file representation UxPlay itself uses — so a widget adapter is
    responsible for converting to/from its own native type."""

    changed = Signal(str)  # emits the flag that changed

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._values: dict[str, str] = {}

    def get(self, flag: str, default: str = "") -> str:
        return self._values.get(flag, default)

    def set(self, flag: str, value: str) -> None:
        if self._values.get(flag, "") == value:
            return
        self._values[flag] = value
        self.changed.emit(flag)

    def as_dict(self) -> dict[str, str]:
        return dict(self._values)


def _wire(
    model: OptionModel,
    flag: str,
    get_widget_value: Callable[[], str],
    set_widget_value: Callable[[str], None],
    widget_signal: Any,
) -> None:
    guard = [False]

    def from_widget(*_args: object) -> None:
        if guard[0]:
            return
        guard[0] = True
        try:
            model.set(flag, get_widget_value())
        finally:
            guard[0] = False

    def from_model(changed_flag: str) -> None:
        if changed_flag != flag or guard[0]:
            return
        guard[0] = True
        try:
            set_widget_value(model.get(flag))
        finally:
            guard[0] = False

    set_widget_value(model.get(flag))
    widget_signal.connect(from_widget)
    model.changed.connect(from_model)


def bind(model: OptionModel, flag: str, widget: QWidget) -> None:
    """Bind `widget` to `flag` on `model`, both directions, re-entrancy
    guarded. Raises TypeError for a widget type with no adapter here."""
    if isinstance(widget, QLineEdit):
        _wire(model, flag, widget.text, widget.setText, widget.textChanged)
    elif isinstance(widget, QCheckBox):
        _wire(
            model,
            flag,
            lambda: "1" if widget.isChecked() else "",
            lambda v: widget.setChecked(v not in ("", "0")),
            widget.toggled,
        )
    elif isinstance(widget, QComboBox):
        _wire(model, flag, widget.currentText, _combo_setter(widget), widget.currentTextChanged)
    elif isinstance(widget, QSpinBox):
        _wire(
            model,
            flag,
            lambda: str(widget.value()),
            lambda v: widget.setValue(int(v)) if v else None,
            widget.valueChanged,
        )
    else:
        raise TypeError(f"option_model.bind() has no adapter for {type(widget).__name__}")


def _combo_setter(widget: QComboBox) -> Callable[[str], None]:
    def set_value(value: str) -> None:
        if not value:
            return
        index = widget.findText(value)
        if index >= 0:
            widget.setCurrentIndex(index)

    return set_value
