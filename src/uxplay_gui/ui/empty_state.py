"""Empty-state placeholder — palette-aware, no hardcoded colors."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QStyle, QVBoxLayout, QWidget

from uxplay_gui.ui.icons import icon


class EmptyState(QWidget):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        icon_name: str = "edit-find",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(6)
        ic = icon(icon_name, QStyle.StandardPixmap.SP_FileDialogInfoView)
        # Use label with icon via QIcon pixmap
        icon_label = QLabel()
        try:
            pm = ic.pixmap(48, 48)
            icon_label.setPixmap(pm)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        except Exception:  # noqa: BLE001, S110
            pass
        lay.addWidget(icon_label)
        t = QLabel(title)
        t.setObjectName("emptyStateTitle")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setWordWrap(True)
        lay.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            s.setWordWrap(True)
            s.setStyleSheet("QLabel { color: palette(mid); }")
            lay.addWidget(s)
