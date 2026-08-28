"""Onboarding QWizard — Welcome → Preflight → Finish.

Reuse existing diagnostics / firewall / mdns / session probes, never runs
sudo or touches system. First-run auto-shows; later via Help menu.
Offscreen-safe: wizard is never created when QT_QPA_PLATFORM==offscreen.
Palette-aware QSS (no hardcoded hex), ModernStyle with card sections.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from uxplay_gui.firewall import detect_firewall, firewall_summary, ports_state
from uxplay_gui.mdns import detect_mdns, mdns_status_text
from uxplay_gui.session import detect_session
from uxplay_gui.supervisor import find_stdbuf_bin, find_uxplay_bin
from uxplay_gui.ui.icons import icon


def _bullet_row(text: str) -> QWidget:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setSpacing(8)
    # themed bullet: use a QLabel with "•" styled via palette(mid)
    bullet = QLabel("•")
    bullet.setStyleSheet("QLabel { color: palette(mid); font-weight: bold; }")
    bullet.setAlignment(Qt.AlignmentFlag.AlignTop)
    lay.addWidget(bullet)
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setTextFormat(Qt.TextFormat.RichText)
    lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lay.addWidget(lab, stretch=1)
    return row


class _IntroPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("Step 1: System Checks")
        self.setSubTitle("A launcher for the UxPlay AirPlay server — not a reimplementation.")
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.setContentsMargins(12, 12, 12, 12)

        intro = QLabel(
            "This wizard checks <b>the only things that actually block startup</b>. "
            "Everything is <b>detection-only</b> — no firewall rule or daemon is ever touched, "
            "the app only shows a copy-paste command you can run yourself."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        intro.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(intro)

        # Checklist card — palette-aware via QGroupBox card style
        card = QGroupBox("What will be checked")
        card.setObjectName("introCard")
        card.setStyleSheet(
            "QGroupBox#introCard { border: 1px solid palette(midlight); border-radius: 10px; margin-top: 1.2ex; padding: 8px; background: palette(alternate-base); }"
            "QGroupBox#introCard::title { subcontrol-origin: margin; left: 14px; padding: 0 8px; font-weight: 600; background: palette(window); }"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(8, 8, 8, 8)
        card_lay.setSpacing(2)
        for t in [
            "<b>UxPlay</b> binary and <b>stdbuf</b> present",
            "<b>GStreamer</b> sinks probed (<code>gst-inspect-1.0</code>)",
            "<b>Firewall</b> ports <code>35000:35002/tcp+udp</code> + <code>5353/udp</code> <code>224.0.0.251</code>",
            "<b>mDNS</b> backend — <code>Avahi</code> vs <code>systemd-resolved</code>",
        ]:
            card_lay.addWidget(_bullet_row(t))
        lay.addWidget(card)

        tip = QLabel(
            "Tip: the <b>Advanced</b> page's <b>raw-options</b> box is the answer to “please add option X” — "
            "paste any <code>uxplay</code> flag there (without the leading dash) and it still works."
        )
        tip.setWordWrap(True)
        tip.setTextFormat(Qt.TextFormat.RichText)
        tip.setStyleSheet("QLabel { font-size: 9pt; }")
        tip.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(tip)
        lay.addStretch(1)


def _check_row(
    title: str,
    detail: str,
    *,
    ok: bool | None = None,
    copy_text: str | None = None,
) -> QWidget:
    """One preflight row: distinct from editable inputs — flat card, not pill-shaped input."""
    row = QFrame()
    row.setFrameShape(QFrame.Shape.NoFrame)
    # Flat, not input-like: subtle alternate-base card, no midlight border that mimics QLineEdit
    row.setStyleSheet(
        "QFrame { border: 1px solid transparent; border-radius: 10px; background: palette(alternate-base); }"
        "QFrame:hover { background: palette(base); border-color: palette(midlight); }"
    )
    row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    lay = QHBoxLayout(row)
    lay.setContentsMargins(10, 8, 10, 8)
    lay.setSpacing(10)

    # Icon: themed, fallback to standard
    if ok is True:
        ic = icon("emblem-default", QStyle.StandardPixmap.SP_DialogApplyButton)
    elif ok is False:
        ic = icon("dialog-error", QStyle.StandardPixmap.SP_MessageBoxCritical)
    else:
        ic = icon("dialog-information", QStyle.StandardPixmap.SP_MessageBoxInformation)
    icon_lab = QLabel()
    try:
        pm = ic.pixmap(20, 20)
        icon_lab.setPixmap(pm)
    except Exception:  # noqa: BLE001
        icon_lab.setText("•")
    icon_lab.setAlignment(Qt.AlignmentFlag.AlignTop)
    lay.addWidget(icon_lab)

    text_box = QWidget()
    v = QVBoxLayout(text_box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    t = QLabel(f"<b>{title}</b>")
    t.setTextFormat(Qt.TextFormat.RichText)
    t.setWordWrap(True)
    v.addWidget(t)
    d = QLabel(detail)
    d.setTextFormat(Qt.TextFormat.RichText)
    d.setWordWrap(True)
    d.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    d.setStyleSheet("QLabel { color: palette(text); }")
    v.addWidget(d)
    lay.addWidget(text_box, stretch=1)

    if copy_text:
        btn = QPushButton("Copy")
        from PySide6.QtGui import QIcon as _QIwiz

        if not _QIwiz.fromTheme("edit-copy").isNull():
            btn.setIcon(icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon))
        btn.setToolTip("Copy command to clipboard")
        btn.clicked.connect(lambda _c=False, c=copy_text: QGuiApplication.clipboard().setText(c))
        btn.setFixedHeight(28)
        lay.addWidget(btn)
    return row


class _PreflightPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("Step 2: Configuration")
        self.setSubTitle(
            "Green means ready and red means action is needed — all fixes are copy-paste, we never run them automatically."
        )
        # Content is built in initializePage; scroll only when needed — avoids always-visible scrollbar with 5 items
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setSizeAdjustPolicy(QScrollArea.SizeAdjustPolicy.AdjustToContents)
        self._scroll_content = QWidget()
        self._scroll_layout = QVBoxLayout(self._scroll_content)
        self._scroll_layout.setContentsMargins(12, 12, 12, 12)
        self._scroll_layout.setSpacing(8)
        self._scroll.setWidget(self._scroll_content)
        outer.addWidget(self._scroll)

    def initializePage(self) -> None:
        # Clear previous rows (probes may have changed)
        lay = self._scroll_layout
        while lay.count():
            item = lay.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.deleteLater()

        # Probe — detection only, never sudo
        uxplay_bin = find_uxplay_bin()
        stdbuf_bin = find_stdbuf_bin()
        session = detect_session()
        try:
            fw_detail = detect_firewall()
        except Exception:  # noqa: BLE001
            fw_detail = {
                "tool": "unknown",
                "active": "unknown",
                "detail": "",
                "command_suggestion": "",
            }
        try:
            mdns_info = detect_mdns()
            mdns_text = mdns_status_text(mdns_info)
            mdns_cmd = str(mdns_info.get("command_suggestion", "") or "")
        except Exception:  # noqa: BLE001
            mdns_text = "Unknown — install avahi or enable systemd-resolved MulticastDNS"
            mdns_cmd = "sudo ufw allow 5353/udp"
            mdns_info = {"command_suggestion": mdns_cmd}
        fw_state = ports_state(raw_line="")
        fw_sum = firewall_summary(fw_state)
        fw_tool = str(fw_detail.get("tool", "unknown"))
        fw_active = str(fw_detail.get("active", "unknown"))
        # Use command_suggestion if firewall module provides one, else generic
        fw_cmd = str(fw_detail.get("command_suggestion", "") or "")
        if not fw_cmd and fw_tool != "unknown":
            # Fallback handled by firewall_commands helper, but preflight has no live ports line
            fw_cmd = "sudo ufw allow 35000:35002/tcp && sudo ufw allow 35000:35002/udp && sudo ufw allow 5353/udp"

        from uxplay_gui.session import is_hyprland

        desktop_raw = session.xdg_current_desktop or ",".join(sorted(session.desktops)) or "(none)"
        hypr = is_hyprland(session)

        # UxPlay row
        ux_ok = uxplay_bin is not None
        ux_detail = (
            f"<code>{uxplay_bin}</code>"
            if ux_ok
            else "Not found — install <code>uxplay ≥1:1.72.1</code> (AUR <code>uxplay-git</code> or package)"
        )
        lay.addWidget(_check_row("UxPlay binary", ux_detail, ok=ux_ok))

        # stdbuf row
        std_ok = stdbuf_bin is not None
        std_detail = (
            f"<code>{stdbuf_bin}</code> — required so the log pane is live (block-buffered otherwise)"
            if std_ok
            else "Missing — install <code>coreutils</code> (provides <code>stdbuf -oL</code>)"
        )
        lay.addWidget(_check_row("stdbuf (coreutils)", std_detail, ok=std_ok))

        # Session row
        session_detail = (
            f"<code>{session.session_type}</code> on <code>{desktop_raw}</code>"
            + (
                " — Hyprland: will suggest <code>windowrulev2 = float, class:^(uxplay)$</code>"
                if hypr
                else ""
            )
            + f"<br><span style='font-size:9pt'>DISPLAY={os.getenv('DISPLAY', '')} "
            f"XDG_SESSION_TYPE={os.getenv('XDG_SESSION_TYPE', '')}</span>"
        )
        lay.addWidget(_check_row("Session / compositor", session_detail, ok=True))

        # Firewall row — preflight has no live ports line, so always neutral (info), not red/green
        fw_ok: bool | None = None
        fw_detail_text = f"{fw_sum}"
        if fw_tool != "unknown":
            fw_detail_text += f"<br><span style='font-size:9pt'>detected: <code>{fw_tool}</code> active={fw_active}</span>"
        else:
            fw_detail_text += "<br><span style='font-size:9pt'>No firewall tool detected — showing generic ports</span>"
        # Only offer copy if we have a command
        lay.addWidget(
            _check_row(
                "Firewall — ports 35000:35002 + 5353/udp",
                fw_detail_text,
                ok=fw_ok,
                copy_text=fw_cmd if fw_cmd else None,
            )
        )

        # mDNS row
        mdns_ok = "available" in mdns_text.lower() and "unknown" not in mdns_text.lower()
        lay.addWidget(
            _check_row(
                "mDNS (AirPlay discovery)",
                mdns_text,
                ok=mdns_ok if "unknown" not in mdns_text.lower() else None,
                copy_text=mdns_cmd if mdns_cmd else None,
            )
        )

        # Footer — diagnostics
        foot = QLabel(
            "<i>Tip: <b>Help → Copy diagnostics</b> (or <code>--diagnostics</code>) copies a redacted report for bug reports. "
            "No file is ever modified without your paste.</i>"
        )
        foot.setWordWrap(True)
        foot.setTextFormat(Qt.TextFormat.RichText)
        foot.setStyleSheet("QLabel { font-size: 9pt; padding-top: 6px; }")
        foot.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(foot)
        lay.addStretch(1)

    def isComplete(self) -> bool:
        return True


class _FinishPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("Step 3: Ready")
        self.setSubTitle(
            "You are set — start the server from the Simple tab. Use Advanced to filter options and preview the config. Open Help for diagnostics."
        )
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(12, 12, 12, 12)

        card = QGroupBox("Where to go next")
        card.setStyleSheet(
            "QGroupBox { border: 1px solid palette(midlight); border-radius: 10px; margin-top: 1.2ex; padding: 8px; background: palette(alternate-base); }"
            "QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 8px; font-weight: 600; background: palette(window); }"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setSpacing(6)
        for title, desc in [
            (
                "<b>Simple</b>",
                "Name, PIN, video/audio sink, Fixed port, <b>Start</b>/<b>Stop</b>, and per-device <b>Allow</b>/<b>Block</b>.",
            ),
            (
                "<b>Advanced</b>",
                "Filter at top, collapsible groups (checkbox in title), sticky preview at bottom — shows the exact <code>uxplayrc</code>.",
            ),
            (
                "<b>Diagnostics</b>",
                "<b>Help → Copy diagnostics</b> (or <code>--diagnostics</code>) copies a redacted report for issues.",
            ),
        ]:
            row = QWidget()
            hl = QHBoxLayout(row)
            hl.setContentsMargins(0, 2, 0, 2)
            hl.setSpacing(8)
            dot = QLabel("•")
            dot.setStyleSheet("QLabel { color: palette(highlight); font-weight: bold; }")
            hl.addWidget(dot)
            txt = QLabel(f"{title}: {desc}")
            txt.setWordWrap(True)
            txt.setTextFormat(Qt.TextFormat.RichText)
            txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            hl.addWidget(txt, stretch=1)
            card_lay.addWidget(row)
        lay.addWidget(card)

        note = QLabel(
            "The wizard won't show again unless you reopen it from <b>Help → Open wizard…</b>."
        )
        note.setWordWrap(True)
        note.setTextFormat(Qt.TextFormat.RichText)
        note.setStyleSheet(
            "QLabel { font-size: 9pt; color: palette(windowText); padding-top: 2px; }"
        )
        lay.addWidget(note)
        # No large stretch — keeps page compact, doesn't leave 40% dead gray zone
        lay.addSpacing(8)


class OnboardingWizard(QWizard):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("UxPlay GUI — First run")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        # Avoid permanent underline mnemonics (B, N, F) — cleaner modern look
        try:
            self.setButtonText(QWizard.WizardButton.BackButton, "Back")
            self.setButtonText(QWizard.WizardButton.NextButton, "Next")
            self.setButtonText(QWizard.WizardButton.CancelButton, "Cancel")
            self.setButtonText(QWizard.WizardButton.FinishButton, "Finish")
        except Exception:  # noqa: BLE001, S110
            pass
        self.addPage(_IntroPage())
        self.addPage(_PreflightPage())
        self.addPage(_FinishPage())
        self.setMinimumSize(640, 520)


def should_show_wizard() -> bool:
    """First-run gate: show if QSettings wizard_dismissed != True and not offscreen."""
    if os.getenv("QT_QPA_PLATFORM") == "offscreen":
        return False
    try:
        from PySide6.QtCore import QSettings

        from uxplay_gui import paths

        s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        return not bool(s.value("wizard_dismissed", False))
    except Exception:  # noqa: BLE001
        return False


def mark_wizard_dismissed() -> None:
    try:
        from PySide6.QtCore import QSettings

        from uxplay_gui import paths

        s = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        s.setValue("wizard_dismissed", True)
    except Exception:  # noqa: BLE001, S110
        pass
