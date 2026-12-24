"""Simple setup wizard — firewall + auto port. Same PySide6 + QSS as main window."""

from __future__ import annotations

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from uxplay_gui import paths
from uxplay_gui.firewall import commands_for, detect_firewall
from uxplay_gui.option_model import OptionModel


def _describe_firewall(tool: str, active: object) -> str:
    """Plain-language firewall detection line — no dev-style `active=unknown` tokens."""
    if tool == "unknown":
        return "Could not detect a firewall (checked ufw, firewalld, nft)."
    if active is True:
        return f"Detected firewall: {tool} (currently on)."
    if active is False:
        return f"Detected firewall: {tool} (currently off)."
    return f"Detected firewall: {tool} (couldn't confirm if it's on)."


class PortDialog(QDialog):
    """Auto vs Fixed port picker. Same QSS."""

    def __init__(self, model: OptionModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Change port")
        self.setMinimumWidth(360)
        self._model = model

        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(20, 20, 20, 20)

        title = QLabel("Network port")
        title.setObjectName("fieldLabel")
        lay.addWidget(title)

        hint = QLabel(
            "Auto picks new ports each start, so a firewall cannot be opened for them. "
            "With a firewall on, use Fixed and add its rule."
        )
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.auto_radio = QRadioButton("Automatic — let the system pick")
        self.fixed_radio = QRadioButton("Fixed port")
        lay.addWidget(self.auto_radio)
        lay.addWidget(self.fixed_radio)

        row = QHBoxLayout()
        row.addSpacing(28)
        self.spin = QSpinBox()
        # uxplay uses n, n+1 and n+2, all of which must be <= 65535
        self.spin.setRange(1024, 65533)
        self.spin.setValue(35000)
        self.spin.setMinimumWidth(140)
        # hide the two tiny arrow icons on the right — they clip with the modern pill style
        self.spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        row.addWidget(self.spin)
        row.addStretch(1)
        lay.addLayout(row)

        # init from model
        is_fixed = self._model.get("p?") == "1"
        self.auto_radio.setChecked(not is_fixed)
        self.fixed_radio.setChecked(is_fixed)
        try:
            v = int(self._model.get("p") or "35000")
            if 1024 <= v <= 65533:
                self.spin.setValue(v)
        except Exception:
            pass
        self.spin.setEnabled(is_fixed)
        self.auto_radio.toggled.connect(lambda c: self.spin.setEnabled(not c))

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("ghostButton")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Save")
        ok.setObjectName("primaryButton")
        ok.clicked.connect(self.accept)
        btn_row.addWidget(cancel)
        btn_row.addWidget(ok)
        lay.addLayout(btn_row)

    def accept(self) -> None:
        is_fixed = self.fixed_radio.isChecked()
        self._model.set("p?", "1" if is_fixed else "")
        if is_fixed:
            self._model.set("p", str(self.spin.value()))
        else:
            self._model.set("p", "")
        # persist
        s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        s.setValue("p?", self._model.get("p?"))
        s.setValue("p", self._model.get("p"))
        super().accept()


class SimpleSetupWizard(QWizard):
    def __init__(self, model: OptionModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._model = model
        self.setWindowTitle("Setup")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        self.setMinimumSize(560, 520)
        self.resize(580, 540)

        # pages
        self.addPage(IntroPage())
        self.addPage(PortFirewallPage(self._model))

        self.setButtonText(QWizard.WizardButton.FinishButton, "Done")
        self.setButtonText(QWizard.WizardButton.NextButton, "Next")
        self.setButtonText(QWizard.WizardButton.BackButton, "Back")

        # Next/Done are the forward action — give them the same visual weight
        # as the main window's primary button so they don't read the same as Cancel.
        for role in (QWizard.WizardButton.NextButton, QWizard.WizardButton.FinishButton):
            btn = self.button(role)
            if btn is not None:
                btn.setObjectName("primaryButton")


class IntroPage(QWizardPage):
    def __init__(self) -> None:
        super().__init__()
        self.setTitle("Welcome to UxPlay")
        self.setSubTitle("One-minute setup — port and firewall.")

        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(16, 16, 16, 16)

        card = QWidget()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 16, 16, 16)
        card_lay.setSpacing(10)

        t = QLabel("What will be checked")
        t.setObjectName("fieldLabel")
        card_lay.addWidget(t)

        for txt in [
            "• <b>Port</b> — Auto is the default. With a firewall on, switch to a fixed port.",
            "• <b>Firewall</b> — we detect your firewall (ufw / firewalld) and show the exact commands.",
            "• Nothing is changed automatically — you copy and run the commands yourself.",
        ]:
            lab = QLabel(txt)
            lab.setObjectName("hintLabel")
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            card_lay.addWidget(lab)

        lay.addStretch(1)
        lay.addWidget(card)
        lay.addStretch(2)

        hint = QLabel("Click Next to check your system.")
        hint.setObjectName("hintLabel")
        hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(hint)


class PortFirewallPage(QWizardPage):
    def __init__(self, model: OptionModel) -> None:
        super().__init__()
        self.setTitle("Port & Firewall")
        self.setSubTitle(
            "Auto port is fine without a firewall. With one on, use a fixed port."
        )
        self._model = model

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)
        lay = QVBoxLayout(content)
        lay.setSpacing(16)
        lay.setContentsMargins(16, 16, 16, 16)

        # Port card
        port_card = QWidget()
        port_card.setObjectName("card")
        pl = QVBoxLayout(port_card)
        pl.setContentsMargins(16, 16, 16, 16)
        pl.setSpacing(10)

        self.port_label = QLabel()
        self.port_label.setObjectName("fieldLabel")
        pl.addWidget(self.port_label)

        self.port_hint = QLabel()
        self.port_hint.setObjectName("hintLabel")
        self.port_hint.setWordWrap(True)
        pl.addWidget(self.port_hint)

        btn_row = QHBoxLayout()
        self.change_btn = QPushButton("Change port")
        self.change_btn.setObjectName("ghostButton")
        self.change_btn.clicked.connect(self._on_change_port)
        btn_row.addWidget(self.change_btn)
        btn_row.addStretch(1)
        pl.addLayout(btn_row)

        lay.addWidget(port_card)

        # Firewall card
        fw_card = QWidget()
        fw_card.setObjectName("cardSecondary")
        fl = QVBoxLayout(fw_card)
        fl.setContentsMargins(16, 14, 16, 14)
        fl.setSpacing(10)

        self.fw_title = QLabel("Firewall")
        self.fw_title.setObjectName("fieldLabel")
        fl.addWidget(self.fw_title)

        self.fw_summary = QLabel()
        self.fw_summary.setObjectName("hintLabel")
        self.fw_summary.setWordWrap(True)
        fl.addWidget(self.fw_summary)

        # per-line commands — each row has mono label + Copy button
        self.fw_cmds_container = QWidget()
        self.fw_cmds_layout = QVBoxLayout(self.fw_cmds_container)
        self.fw_cmds_layout.setContentsMargins(0, 0, 0, 0)
        self.fw_cmds_layout.setSpacing(6)
        fl.addWidget(self.fw_cmds_container)

        copy_all_row = QHBoxLayout()
        self.copy_btn = QPushButton("Copy all")
        self.copy_btn.setObjectName("ghostButton")
        self.copy_btn.setToolTip("Copy all lines at once — paste runs each line")
        self.copy_btn.clicked.connect(self._on_copy)
        copy_all_row.addWidget(self.copy_btn)
        copy_all_hint = QLabel("or copy each line separately")
        copy_all_hint.setObjectName("hintLabel")
        copy_all_row.addWidget(copy_all_hint)
        copy_all_row.addStretch(1)
        fl.addLayout(copy_all_row)

        self.fw_detail = QLabel()
        self.fw_detail.setObjectName("hintLabel")
        self.fw_detail.setWordWrap(True)
        fl.addWidget(self.fw_detail)

        lay.addWidget(fw_card)
        lay.addStretch(1)

        # react to model changes
        try:
            self._model.changed.connect(self._refresh)
        except Exception:
            pass

        self._refresh()

    def _refresh(self, *_a: object) -> None:
        base: int | None = None
        if self._model.get("p?") == "1":
            try:
                base = int(self._model.get("p") or "35000")
            except ValueError:
                base = 35000
            self.port_label.setText(f"Port: Fixed {base} → {base}:{base + 2}/tcp+udp")
            self.port_hint.setText(
                "Fixed port needs a stable firewall rule. Click Change port to go back to Auto."
            )
            self.fw_summary.setText("Firewall: copy the commands below to open your fixed port.")
        else:
            self.port_label.setText("Port: Automatic — different ports on each start")
            self.port_hint.setText(
                "Fine without a firewall. If yours is on, choose Change port and use a fixed one."
            )
            self.fw_summary.setText(
                "Automatic ports cannot be opened in a firewall, so only the discovery rule "
                "(5353/udp) is shown."
            )

        try:
            info = detect_firewall()
        except Exception:
            info = {"tool": "unknown", "active": "unknown"}
        tool = str(info.get("tool", "unknown"))
        self.fw_detail.setText(_describe_firewall(tool, info.get("active", "unknown")))
        self._cmds = commands_for(tool, base)
        self._rebuild_firewall_rows(self._cmds)

    def _rebuild_firewall_rows(self, cmds: list[str]) -> None:
        # clear old rows
        while self.fw_cmds_layout.count():
            item = self.fw_cmds_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            lay = item.layout()
            if lay is not None:
                while lay.count():
                    sub = lay.takeAt(0)
                    ww = sub.widget()
                    if ww is not None:
                        ww.deleteLater()
        for cmd in cmds:
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            lab = QLabel(cmd)
            lab.setObjectName("hintLabel")
            lab.setStyleSheet(
                "QLabel { font-family: monospace; background: #FFFFFF; border: 1px solid #D1D1D6; border-radius: 8px; padding: 6px 10px; }"
            )
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            rl.addWidget(lab, stretch=1)
            btn = QPushButton("Copy")
            btn.setObjectName("ghostButton")
            btn.setFixedWidth(64)
            btn.clicked.connect(lambda _c=False, c=cmd, b=btn: self._on_copy_one(c, b))  # noqa: B023
            rl.addWidget(btn)
            self.fw_cmds_layout.addWidget(row)

    def _on_copy_one(self, cmd: str, btn: QPushButton) -> None:
        try:
            QApplication.clipboard().setText(cmd)
            orig = btn.text()
            btn.setText("Copied!")
            btn.setEnabled(False)
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1200, lambda: (btn.setText(orig), btn.setEnabled(True)))
        except Exception:
            pass

    def _on_change_port(self) -> None:
        dlg = PortDialog(self._model, self)
        # apply QSS from parent wizard
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh()
            # persist
            s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
            s.setValue("p?", self._model.get("p?"))
            s.setValue("p", self._model.get("p"))

    def _on_copy(self) -> None:
        try:
            text = "\n".join(getattr(self, "_cmds", []))
            if text:
                QApplication.clipboard().setText(text)
                QMessageBox.information(
                    self,
                    "Copied",
                    "All commands copied — paste in a terminal, each line runs separately (needs sudo).",
                )
        except Exception:
            pass
