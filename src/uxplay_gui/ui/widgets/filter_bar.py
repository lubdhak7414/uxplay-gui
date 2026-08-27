"""Filter bar for the Advanced page — debounced text filter over flags/descriptions."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QStyle, QWidget

from uxplay_gui.ui.icons import icon


class FilterBar(QWidget):
    """Single-line search. Wraps a QLineEdit with clear button and find icon.

    Emits ``filterChanged`` debounced by the caller (AdvancedPage) via
    textChanged → 150 ms singleShot; this widget itself emits synchronously.
    """

    filterChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        self.edit.setObjectName("filterEdit")
        self.edit.setPlaceholderText("Filter options…  (flag, description, group)")
        self.edit.setClearButtonEnabled(True)
        # Left magnifying glass — themed edit-find/system-search, fallback to no icon if unavailable
        try:
            themed = icon("edit-find", QStyle.StandardPixmap.SP_MessageBoxInformation)
            # Only add action if themed icon resolved to a real pixmap (not the fallback document grid)
            # On headless offscreen the fallback is still a valid pixmap but we prefer no wrong icon
            # over a mismatched one: check if fromTheme actually had an entry.
            from PySide6.QtGui import QIcon as _QIcon

            has_theme = (
                not _QIcon.fromTheme("edit-find").isNull()
                or not _QIcon.fromTheme("system-search").isNull()
            )
            if has_theme:
                act = self.edit.addAction(
                    themed,
                    QLineEdit.ActionPosition.LeadingPosition,
                )
                _ = act
            else:
                # Try system-search as second name
                alt = icon("system-search", QStyle.StandardPixmap.SP_MessageBoxInformation)
                if not _QIcon.fromTheme("system-search").isNull():
                    act = self.edit.addAction(
                        alt,
                        QLineEdit.ActionPosition.LeadingPosition,
                    )
                    _ = act
                # else: no icon — placeholder text is enough, avoids generic document badge
        except Exception:  # noqa: BLE001, S110
            pass
        self.edit.textChanged.connect(self.filterChanged.emit)
        lay.addWidget(self.edit)

    def text(self) -> str:
        return self.edit.text()

    def set_text(self, text: str) -> None:
        self.edit.setText(text)

    def clear(self) -> None:
        self.edit.clear()
