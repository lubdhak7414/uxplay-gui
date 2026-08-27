"""Onboarding QWizard — Welcome → Preflight → Finish.

Reuse existing diagnostics / firewall / mdns / session probes, never runs
sudo or touches system. First-run auto-shows; later via Help menu.
Offscreen-safe: wizard is never created when QT_QPA_PLATFORM==offscreen.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from uxplay_gui.diagnostics import collect_environment
from uxplay_gui.firewall import detect_firewall, firewall_summary, ports_state
from uxplay_gui.mdns import detect_mdns, mdns_status_text
from uxplay_gui.session import detect_session
from uxplay_gui.supervisor import find_stdbuf_bin, find_uxplay_bin


class _IntroPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("Welcome to UxPlay GUI")
        self.setSubTitle("A launcher for the UxPlay AirPlay server — not a reimplementation.")
        lay = QVBoxLayout(self)
        lab = QLabel(
            "This wizard checks the only things that actually block startup:\n"
            "• UxPlay binary and stdbuf present\n"
            "• GStreamer sinks probed\n"
            "• Firewall ports (35000:35002 + 5353/udp 224.0.0.251)\n"
            "• mDNS backend (Avahi vs systemd-resolved)\n\n"
            "Everything is detection-only. No firewall rule or daemon is ever touched — "
            "the app only shows a copy-paste command.\n\n"
            "Tip: the Advanced page's raw-options box is the answer to “please add option X”."
        )
        lab.setWordWrap(True)
        lay.addWidget(lab)


class _PreflightPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("Preflight")
        self.setSubTitle("Copy-paste fixes if anything is red.")

    def initializePage(self) -> None:
        # Rebuild content each time page is shown (probes may have changed)
        # Remove old children
        old = self.findChildren(QWidget)
        for w in old:
            # Keep wizard internal widgets; only rebuild our custom layout's children
            pass
        # Simplest: clear layout and rebuild
        lay0 = self.layout()
        if lay0 is not None:
            while lay0.count():
                item = lay0.takeAt(0)
                if item is not None:
                    wdg = item.widget()
                    if wdg is not None:
                        wdg.deleteLater()
        else:
            self.setLayout(QVBoxLayout())

        lay = self.layout()
        assert lay is not None

        # Probe
        uxplay_bin = find_uxplay_bin()
        stdbuf_bin = find_stdbuf_bin()
        env = collect_environment()
        env["uxplay_bin"] = uxplay_bin or "<not found>"
        env["stdbuf_bin"] = stdbuf_bin or "<not found>"
        session = detect_session()
        try:
            fw_detail = detect_firewall()
        except Exception:  # noqa: BLE001
            fw_detail = {"tool": "unknown", "active": "unknown", "detail": ""}
        try:
            mdns_info = detect_mdns()
            mdns_text = mdns_status_text(mdns_info)
        except Exception:  # noqa: BLE001
            mdns_text = "mDNS: unknown (install avahi or enable systemd-resolved MulticastDNS)"
        # Firewall ports state: we don't have a live ports line, so generic hint
        fw_state = ports_state(raw_line="")
        fw_sum = firewall_summary(fw_state)

        from uxplay_gui.session import is_hyprland

        desktop_raw = session.xdg_current_desktop or ",".join(sorted(session.desktops)) or "(none)"
        hypr = "Hyprland hint applies" if is_hyprland(session) else "no special handling"
        lines = [
            f"<b>UxPlay:</b> {uxplay_bin or '<b style="color:palette(mid)">not found — install uxplay ≥1:1.72.1</b>'}",
            f"<b>stdbuf:</b> {stdbuf_bin or '<b>missing — install coreutils</b>'}",
            f"<b>Session:</b> {session.session_type} ({desktop_raw}) — {hypr}",
            f"<b>Firewall:</b> {fw_sum} — {fw_detail.get('tool', 'unknown')} active={fw_detail.get('active', 'unknown')}",
            f"<b>mDNS:</b> {mdns_text}",
            f"<b>Wayland:</b> XDG_SESSION_TYPE={os.getenv('XDG_SESSION_TYPE', '')} QT_QPA_PLATFORM={os.getenv('QT_QPA_PLATFORM', '')}",
            "",
            "<i>Diagnostics copy (redacted) is available via Help → Copy diagnostics.</i>",
        ]
        lab = QLabel("<br>".join(lines))
        lab.setWordWrap(True)
        # Make selectable; Qt API is correct as typed, no ignore needed
        lab.setTextInteractionFlags(
            lab.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        lay.addWidget(lab)

    def isComplete(self) -> bool:
        return True


class _FinishPage(QWizardPage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle("You're set")
        self.setSubTitle("Simple page → Start. Advanced → filter & preview.")
        lay = QVBoxLayout(self)
        lab = QLabel(
            "• <b>Simple</b>: name, PIN, video/audio sink, Fixed port, Start/Stop, device allow/block.\n"
            "• <b>Advanced</b>: filter at top, collapsible groups (checkbox in title), sticky preview at bottom.\n"
            "• <b>Diagnostics</b>: Help → Copy diagnostics (or --diagnostics) for bug reports.\n\n"
            "The wizard won't show again unless you reopen it from Help."
        )
        lab.setWordWrap(True)
        lay.addWidget(lab)


class OnboardingWizard(QWizard):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("UxPlay GUI — First run")
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.setOption(QWizard.WizardOption.NoBackButtonOnStartPage, True)
        self.addPage(_IntroPage())
        self.addPage(_PreflightPage())
        self.addPage(_FinishPage())
        self.setMinimumSize(560, 420)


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
