"""Sticky preview bar: live effective uxplay command / rc file.

Watches OptionModel + RawOptionsBox and shows the exact rc file content
that will be written on Start. Palette-aware (uses alternate-base).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from uxplay_gui import advanced_options, rcfile
from uxplay_gui.helpdoc import OptionSpec
from uxplay_gui.option_model import OptionModel
from uxplay_gui.ui.icons import icon


class PreviewBar(QWidget):
    def __init__(
        self,
        specs: list[OptionSpec],
        model: OptionModel,
        raw_box_getter: object,  # callable -> tuple[str,...]
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._specs = specs
        self._model = model
        self._raw_getter = raw_box_getter
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(4)

        title = QLabel("Effective config preview — what Start will write")
        title.setStyleSheet("QLabel { font-weight: 600; }")
        lay.addWidget(title)

        row = QWidget()
        row_lay = QHBoxLayout(row)
        row_lay.setContentsMargins(0, 0, 0, 0)
        self.preview_label = QLabel("")
        self.preview_label.setObjectName("previewLabel")
        self.preview_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview_label.setWordWrap(True)
        self.preview_label.setStyleSheet("QLabel#previewLabel { font-family: monospace; }")
        # Use a scroll area for long previews? Keep simple label with wordWrap, inside a scroll
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMaximumHeight(96)
        scroll.setWidget(self.preview_label)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        row_lay.addWidget(scroll, stretch=1)

        self.copy_button = QPushButton("Copy")
        _copy_ic = icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon)
        # Avoid floppy fallback when no theme — text-only is less confusing than floppy
        from PySide6.QtGui import QIcon as _QIcon1

        if not _QIcon1.fromTheme("edit-copy").isNull():
            self.copy_button.setIcon(_copy_ic)
        # else: no icon — placeholder avoids 3.5" floppy misread as "Save"
        self.copy_button.setToolTip("Copy effective rc file to clipboard")
        self.copy_button.clicked.connect(self._on_copy)
        row_lay.addWidget(self.copy_button)

        lay.addWidget(row)

        hint = QLabel(
            "This is the verbatim <b>uxplayrc</b> — one option per line, no dashes. Matches what diagnostics copies."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("QLabel { color: palette(mid); font-size: 9pt; }")
        lay.addWidget(hint)

        # Wire live updates
        try:
            model.changed.connect(self._update_preview)
        except Exception:  # noqa: BLE001, S110
            pass
        self._update_preview()

    def _collect_raw(self) -> tuple[str, ...]:
        try:
            getter = self._raw_getter
            if callable(getter):
                return tuple(getter())  # type: ignore[operator,unused-ignore]
        except Exception:  # noqa: BLE001, S110
            pass
        return ()

    def _update_preview(self, *_args: object) -> None:
        try:
            eff_specs = self._specs or advanced_options.SIMPLE_FALLBACK_SPECS
            opts = advanced_options.build_advanced_options(eff_specs, self._model)
            raw = self._collect_raw()
            text = rcfile.render(opts, raw)
            # Show placeholder when empty
            if not text.strip():
                text = "(empty — defaults only)"
            # Add a one-line command hint on top: uxplay <args>
            # Re-use same opts to build a shell-like command for preview (no validation)
            parts: list[str] = ["uxplay"]
            for o in opts:
                if o.value:
                    # Quote values containing spaces
                    v = f'"{o.value}"' if " " in o.value else o.value
                    parts.append(f"-{o.flag} {v}")
                else:
                    parts.append(f"-{o.flag}")
            for r in raw:
                if r.strip():
                    parts.append(r.strip())
            cmd = " ".join(parts)
            # Label shows rc file + command hint (two sections)
            display = f"{text}\n\n# equivalent: {cmd}"
            self.preview_label.setText(display)
            self.preview_label.setToolTip(display)
        except Exception:  # noqa: BLE001
            self.preview_label.setText("(preview unavailable)")

    def refresh(self) -> None:
        self._update_preview()

    def _on_copy(self) -> None:
        try:
            # Copy only the rc file (first section before # equivalent)
            txt = self.preview_label.text().split("\n\n# equivalent:")[0]
            QApplication.clipboard().setText(txt)
        except Exception:  # noqa: BLE001, S110
            pass
