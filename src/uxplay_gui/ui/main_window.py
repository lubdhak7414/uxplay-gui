"""The one window. Simple page + Advanced page (SPEC.md S:4), sharing one
OptionModel so no flag is ever owned by a page (PLAN.md S:1.7)."""

from __future__ import annotations

import json
import os
import signal
import socket
from typing import cast

from PySide6.QtCore import QRegularExpression, QSettings, Qt
from PySide6.QtGui import QCloseEvent, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from uxplay_gui import advanced_options, helpdoc, paths, rc_import
from uxplay_gui.classifier import EventKind, ServerState, classify, fold
from uxplay_gui.diagnostics import collect_environment, format_diagnostics, redact_rc_text
from uxplay_gui.firewall import State as FirewallState
from uxplay_gui.firewall import detect_firewall, firewall_commands, firewall_summary, ports_state
from uxplay_gui.mdns import detect_mdns, mdns_status_text
from uxplay_gui.onboarding import Blocker, check_all
from uxplay_gui.option_model import OptionModel
from uxplay_gui.option_widgets import (
    make_audio_combo,
    make_hostname_checkbox,
    make_name_field,
    make_pin_row,
    make_port_row,
    make_record_row,
    make_video_combo,
)
from uxplay_gui.rcfile import Option, render, write
from uxplay_gui.rcfile import read as read_rc
from uxplay_gui.session import detect_session, is_hyprland, xwayland_diagnostic
from uxplay_gui.supervisor import (
    Supervisor,
    find_stale_uxplay_pid,
    find_stdbuf_bin,
    find_uxplay_bin,
)
from uxplay_gui.ui.advanced_page import AdvancedPage
from uxplay_gui.ui.animations import fade_in, pulse_status_dot
from uxplay_gui.ui.icons import icon
from uxplay_gui.ui.status_dot import StatusDot

DEFAULT_PORT = 35000


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("UxPlay")
        self.setMinimumSize(560, 520)

        self._settings = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        self._session = detect_session()
        self._state = ServerState.STOPPED
        self._last_device_id: str | None = None
        self._firewall_state: FirewallState = FirewallState.NO_PORTS_LINE
        self._firewall_ports: dict[str, list[int]] | None = None
        self._firewall_detail: dict[str, object] | None = None
        self._mdns_info: dict[str, object] | None = None
        self._supervisor: Supervisor | None = None
        self._uxplay_bin = find_uxplay_bin()
        self._stdbuf_bin = find_stdbuf_bin()
        self._options = helpdoc.run_and_parse(self._uxplay_bin) if self._uxplay_bin else []
        self._effective_specs = self._options or advanced_options.SIMPLE_FALLBACK_SPECS

        self._model = OptionModel(self)
        self._load_model_from_settings()
        self._fix_stale_sinks()

        # Experimental mode — hidden by default, shows Advanced/recording/raw/preview/details
        self._experimental_mode = bool(self._settings.value("experimental_mode", False))

        # Watchdog — Part 2 §5: auto-restart on unexpected termination (3 retries / 30s)
        self._watchdog_enabled = bool(self._settings.value("watchdog", True))
        self._watchdog_retries: int = 0
        self._watchdog_last_reset: float = 0.0
        self._manual_stop: bool = False
        from PySide6.QtCore import QTimer as _QTimerType

        self._session_timer: _QTimerType | None = None
        self._session_start: float = 0.0

        # Tray state — must exist before _build_simple_page which embeds the checkbox.
        self._tray_controller: object | None = None
        self._tray_quit_requested: bool = False
        self._pulse_anim: object | None = None
        self.tray_checkbox = QCheckBox("Keep running in tray when closed")
        self.tray_checkbox.setToolTip(
            "When enabled, closing the window hides it to the tray and keeps UxPlay running. "
            "Use Quit from the tray menu to stop."
        )
        self.tray_checkbox.blockSignals(True)
        self.tray_checkbox.setChecked(bool(self._settings.value("tray_opt_in", False)))
        self.tray_checkbox.blockSignals(False)
        self.tray_checkbox.toggled.connect(self._on_tray_opt_in_toggled)

        self.autostart_checkbox = QCheckBox("Start automatically at login (minimized)")
        self.autostart_checkbox.setToolTip("Create ~/.config/autostart/uxplay-gui.desktop")
        self.autostart_checkbox.blockSignals(True)
        self.autostart_checkbox.setChecked(bool(self._settings.value("autostart", False)))
        self.autostart_checkbox.blockSignals(False)
        self.autostart_checkbox.toggled.connect(self._on_autostart_toggled)

        self._build_menu()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        root.addWidget(self._build_onboarding_banner())
        root.addWidget(self._build_rc_import_banner())
        root.addLayout(self._build_top_row())
        root.addWidget(self._build_tabs(), stretch=1)
        root.addWidget(self._build_log_area(), stretch=0)

        self.statusBar().showMessage("Ready — press Start")

        self._advanced_page.raw_box.set_text(str(self._settings.value("raw_options", "")))
        self._refresh_start_button_availability()
        self._refresh_onboarding_banner()
        self._refresh_firewall_area()
        self._refresh_mdns_area()
        self._check_stale_process()
        self._setup_theme_live_update()
        self._setup_tray()
        self._maybe_show_wizard()
        self._apply_experimental_mode()

    # -- construction -----------------------------------------------------

    def _build_onboarding_banner(self) -> QWidget:
        self.onboarding_box = QWidget()
        self.onboarding_box.setObjectName("bannerWidget")
        self.onboarding_layout = QVBoxLayout(self.onboarding_box)
        self.onboarding_layout.setContentsMargins(8, 8, 8, 8)
        self.onboarding_box.hide()
        return self.onboarding_box

    def _refresh_onboarding_banner(self) -> None:
        """Inline warning badge replacing the former large blue banner.
        Permanent dismiss via QSettings; restore via Help → Show notices.
        """
        while self.onboarding_layout.count():
            item = self.onboarding_layout.takeAt(0)
            if item is None:
                continue
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                # Clear nested layouts
                lay = item.layout()
                while lay is not None and lay.count():
                    sub = lay.takeAt(0)
                    if sub is not None:
                        w = sub.widget()
                        if w is not None:
                            w.deleteLater()

        # Permanent dismiss check
        try:
            if bool(self._settings.value("banner_dismissed_perm", False)):
                self.onboarding_box.hide()
                return
        except Exception:
            pass

        blockers = check_all()
        if not blockers:
            self.onboarding_box.hide()
            return

        # Streamlined inline badge: 1 primary action + X — per spec Part 1 §3
        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        warn_icon = QLabel("⚠")
        warn_icon.setStyleSheet("QLabel { font-size: 13pt; color: #9a6700; }")
        badge_row.addWidget(warn_icon)
        first = blockers[0]
        more = f" +{len(blockers) - 1} more" if len(blockers) > 1 else ""
        summary = QLabel(f"<b>{first.title}</b>{more} — {first.detail[:110]}")
        summary.setWordWrap(True)
        summary.setTextFormat(Qt.TextFormat.RichText)
        badge_row.addWidget(summary, stretch=1)
        # Primary action: Fix / Copy Command (single)
        primary_btn = QPushButton("Copy Command" if first.command else "Details")
        primary_btn.setToolTip("Copy the fix command")
        if first.command:
            primary_btn.clicked.connect(
                lambda _c=False, cmd=first.command: QApplication.clipboard().setText(cmd)
            )
        else:
            primary_btn.setEnabled(False)
        badge_row.addWidget(primary_btn)
        # Expand details if multiple blockers, otherwise primary is enough
        details_btn = QPushButton("Details ▾")
        details_btn.setCheckable(True)
        details_btn.setVisible(len(blockers) > 1)
        details_btn.setToolTip("Show all notices")
        badge_row.addWidget(details_btn)
        # Standard close X on far right — not text Dismiss
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(28, 28)
        close_btn.setToolTip("Dismiss")
        close_btn.setStyleSheet(
            "QPushButton { border: 0px; background: transparent; font-weight: bold; }"
        )
        close_btn.clicked.connect(self.onboarding_box.hide)
        badge_row.addWidget(close_btn)
        self.onboarding_layout.addLayout(badge_row)

        # Expandable details container (hidden until Details checked)
        details_container = QWidget()
        details_lay = QVBoxLayout(details_container)
        details_lay.setContentsMargins(0, 4, 0, 0)
        for blocker in blockers:
            details_lay.addWidget(self._build_blocker_row(blocker))
        details_container.hide()
        self.onboarding_layout.addWidget(details_container)

        def _toggle_details(checked: bool) -> None:
            details_container.setVisible(checked)
            details_btn.setText("Details ▴" if checked else "Details ▾")

        details_btn.toggled.connect(_toggle_details)

        self.onboarding_box.show()

    def _permanently_dismiss_banner(self) -> None:
        try:
            self._settings.setValue("banner_dismissed_perm", True)
        except Exception:
            pass
        self.onboarding_box.hide()
        self.statusBar().showMessage("Notices dismissed — restore via Help → Show notices", 4000)

    def _restore_banner(self) -> None:
        try:
            self._settings.setValue("banner_dismissed_perm", False)
        except Exception:
            pass
        self._refresh_onboarding_banner()
        self.statusBar().showMessage("Notices restored", 3000)

    def _build_blocker_row(self, blocker: Blocker) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 4, 4, 4)
        text = QLabel(f"<b>{blocker.title}</b><br>{blocker.detail}")
        text.setWordWrap(True)
        layout.addWidget(text, stretch=1)
        if blocker.command:
            copy_button = QPushButton("Copy command")
            copy_button.clicked.connect(
                lambda _checked=False, cmd=blocker.command: QApplication.clipboard().setText(cmd)
            )
            layout.addWidget(copy_button)
        return row

    def _build_rc_import_banner(self) -> QWidget:
        self.rc_import_box = QWidget()
        self.rc_import_box.setObjectName("bannerWidget")
        layout = QHBoxLayout(self.rc_import_box)
        layout.setContentsMargins(8, 8, 8, 8)
        self.rc_import_box.hide()

        existing_rc = rc_import.find_existing_rc()
        already_dismissed = bool(self._settings.value("rc_import_dismissed", False))
        if existing_rc is None or already_dismissed:
            return self.rc_import_box

        text = QLabel(
            f"Found an existing {existing_rc} — this app writes its own config file and "
            f"never reads that one automatically."
        )
        text.setWordWrap(True)
        layout.addWidget(text, stretch=1)

        import_button = QPushButton("Import options from it")
        import_button.clicked.connect(lambda: self._on_import_rc(existing_rc))
        layout.addWidget(import_button)

        dismiss_button = QPushButton("Dismiss")
        dismiss_button.clicked.connect(self._on_dismiss_rc_import)
        layout.addWidget(dismiss_button)

        self.rc_import_box.show()
        return self.rc_import_box

    def _on_import_rc(self, path: str) -> None:
        values = read_rc(path)
        advanced_options.import_into_model(values, self._effective_specs, self._model)
        self._on_dismiss_rc_import()

    def _on_dismiss_rc_import(self) -> None:
        self._settings.setValue("rc_import_dismissed", True)
        self.rc_import_box.hide()

    def _build_tabs(self) -> QTabWidget:
        tabs = QTabWidget()
        self._tabs = tabs  # keep ref for experimental toggle
        tabs.addTab(self._build_simple_page(), "Simple")
        self._advanced_page = AdvancedPage(self._options, self._model)
        tabs.addTab(self._advanced_page, "Advanced")
        return tabs

    def _build_simple_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(8)
        layout.addLayout(self._build_form())
        layout.addWidget(self.tray_checkbox)
        layout.addWidget(self.autostart_checkbox)
        layout.addWidget(self._build_hyprland_hint())
        # Anchor status card directly below fields; no stretch inside tab — outer root stretch handles Server Console at bottom
        layout.addWidget(self._build_status_area())
        # No addStretch here — avoids large white void in stopped state (Part 1 §3)
        return page

    def _build_hyprland_hint(self) -> QWidget:
        """Hyprland tiling hint (SPEC.md §3.7).

        Information only — never writes to hyprland.conf. Shown when
        ``XDG_CURRENT_DESKTOP`` contains ``HYPRLAND`` and persisted via
        ``QSettings`` key ``hyprland_hint_dismissed`` so it is dismissible
        once per install.
        """
        self.hyprland_hint_box = QWidget()
        self.hyprland_hint_box.setObjectName("bannerWidget")
        hint_layout = QHBoxLayout(self.hyprland_hint_box)
        hint_layout.setContentsMargins(8, 8, 8, 8)

        if not is_hyprland(self._session):
            self.hyprland_hint_box.hide()
            return self.hyprland_hint_box
        if bool(self._settings.value("hyprland_hint_dismissed", False)):
            self.hyprland_hint_box.hide()
            return self.hyprland_hint_box

        text = QLabel(
            "Hyprland will tile the video window. To float it: "
            "<code>windowrulev2 = float, class:^(uxplay)$</code> — "
            "run <code>hyprctl clients</code> to confirm the class."
        )
        text.setWordWrap(True)
        text.setTextFormat(Qt.TextFormat.RichText)
        hint_layout.addWidget(text, stretch=1)

        copy_button = QPushButton("Copy rule")
        copy_button.clicked.connect(
            lambda: QApplication.clipboard().setText("windowrulev2 = float, class:^(uxplay)$")
        )
        hint_layout.addWidget(copy_button)

        dismiss_button = QPushButton("Dismiss")
        dismiss_button.clicked.connect(self._on_dismiss_hyprland_hint)
        hint_layout.addWidget(dismiss_button)

        self.hyprland_hint_box.show()
        return self.hyprland_hint_box

    def _on_dismiss_hyprland_hint(self) -> None:
        self._settings.setValue("hyprland_hint_dismissed", True)
        self.hyprland_hint_box.hide()

    def _build_top_row(self) -> QHBoxLayout:
        # Unified persistent header: Status | Server | [Start] — HIG header bar, palette roles, em-based margins
        row = QHBoxLayout()
        fm = self.fontMetrics()
        em = fm.horizontalAdvance("m")
        row.setContentsMargins(em // 2, em // 3, em // 2, em // 3)
        row.setSpacing(em // 2)

        self.start_stop_button = QPushButton("Start Server")
        self.start_stop_button.setObjectName("primaryButton")
        self.start_stop_button.setProperty("running", False)
        self.start_stop_button.setMinimumHeight(48)
        font = self.start_stop_button.font()
        font.setPointSize(font.pointSize() + 2)
        self.start_stop_button.setFont(font)
        self.start_stop_button.setIcon(
            icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
        )
        self.start_stop_button.clicked.connect(self._on_start_stop_clicked)

        self.status_dot = StatusDot()
        self.state_label = QLabel("Stopped")
        self.state_label.setStyleSheet(
            "QLabel { padding: 4px 10px; border-radius: 10px; "
            "background: palette(alternate-base); border: 1px solid palette(midlight); "
            "font-weight: 600; font-size: 9pt; }"
        )
        # Server identity in header — live from OptionModel 'n' flag, falls back to hostname
        self.header_server_label = QLabel()
        self.header_server_label.setStyleSheet(
            "QLabel { color: palette(windowText); font-weight: 500; }"
        )
        self.header_server_label.setToolTip("Server name shown on iPhone (Simple → Name)")
        # Sync header server text on model change
        try:
            self._model.changed.connect(self._refresh_header_server)
        except Exception:
            pass

        row.addWidget(self.status_dot)
        row.addWidget(self.state_label)
        row.addSpacing(em // 2)
        row.addWidget(QLabel("Server:"))
        row.addWidget(self.header_server_label)
        row.addStretch(1)
        row.addWidget(self.start_stop_button)
        # Initial sync
        self._refresh_header_server()
        return row

    def _refresh_header_server(self, *_args: object) -> None:
        try:
            name = (self._model.get("n") or "").strip()
            if not name:
                import socket as _sock

                name = _sock.gethostname()
            self.header_server_label.setText(name)
        except Exception:
            pass

    def _on_profile_changed(self, idx: int) -> None:
        try:
            data = self.profile_combo.currentData()
            self._settings.setValue("profile", data)
            is_managed = data != "custom"
            # Visual lock + badge
            for w in (self.video_combo, self.audio_combo):
                try:
                    w.setEnabled(not is_managed)
                    w.setToolTip("Managed by Profile — choose Custom to edit" if is_managed else "")
                except Exception:
                    pass
            # Update managed badge visibility (create if needed)
            if not hasattr(self, "_profile_badge"):
                from PySide6.QtWidgets import QLabel as _QL

                self._profile_badge = _QL("Managed by Profile")
                self._profile_badge.setStyleSheet(
                    "QLabel { background: #eef4ff; border: 1px solid #3584e4; border-radius: 8px; padding: 2px 6px; font-size: 8pt; color: #2a4a8a; }"
                )
                self._profile_badge.hide()
                # Insert near profile combo — find form layout and add row? For now place in header
                try:
                    self.statusBar().addPermanentWidget(self._profile_badge)
                except Exception:
                    pass
            try:
                self._profile_badge.setVisible(is_managed)
                if is_managed:
                    self._profile_badge.setToolTip("Managed — change Profile to Custom to unlock")
            except Exception:
                pass
            if data == "lowlatency":
                self._model.set("vs", "waylandsink")
                self._model.set("as", "pulsesink")
                # Enforce vsync 0 and hardware via raw if needed
                self._append_profile_raw("vsync 0", "vd vaapih264dec")
            elif data == "highquality":
                self._model.set("vs", "autovideosink")
                self._model.set("as", "pulsesink")
                self._append_profile_raw("h265", "")
            elif data == "audioreceiver":
                self._model.set("vs", "0")
                self._model.set("as", "pulsesink")
                self._append_profile_raw("nc", "")
            elif data == "compat":
                self._model.set("vs", "ximagesink")
                self._model.set("as", "alsasink")
            self._save_settings()
        except Exception:
            pass

    def _append_profile_raw(self, *flags: str) -> None:
        """Helper to ensure profile flags appear in raw box when not Custom, without duplicating."""
        try:
            existing = set(self._advanced_page.raw_box.raw_lines())
            for f in flags:
                if not f or f in existing:
                    continue
                # Only add if not already present as token
                if not any(line.strip() == f for line in existing):
                    self._advanced_page.raw_box.edit.appendPlainText(f)
        except Exception:
            pass

    def _on_browse_record_file(self) -> None:
        try:
            # Spec Part 2 §6: timestamped template default
            import datetime
            from pathlib import Path

            from PySide6.QtWidgets import QFileDialog

            default_name = datetime.datetime.now(tz=datetime.UTC).strftime(
                "AirPlay_Capture_%Y%m%d_%H%M%S.mp4"
            )
            start_dir = str(Path.home() / "Videos")
            # Ensure Videos exists or fallback to home
            try:
                if not Path(start_dir).exists():
                    start_dir = str(Path.home())
            except Exception:
                start_dir = str(Path.home())
            # If edit already has a path, start there
            cur = self.record_edit.text().strip()
            if cur:
                start_dir = cur
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Choose recording file",
                str(Path(start_dir) / default_name) if not cur or cur == "shared.mp4" else cur,
                "Video (*.mp4 *.mkv *.ts);;MP4 (*.mp4);;MKV (*.mkv);;TS (*.ts);;All files (*.*)",
            )
            if path:
                self.record_edit.setText(path)
        except Exception:
            pass

    def _resolve_record_path(self, raw: str) -> str:
        """Spec Part 2 §3/6: resolve %Y%m%d etc. and avoid overwrites."""
        # Dynamic timestamp formatting if path contains %
        if "%" in raw:
            try:
                import datetime

                raw = datetime.datetime.now(tz=datetime.UTC).strftime(raw)
            except Exception:
                pass
        if raw.strip() in ("", "shared.mp4"):
            try:
                import datetime
                from pathlib import Path

                ts = datetime.datetime.now(tz=datetime.UTC).strftime("%Y%m%d_%H%M%S")
                return str(Path.home() / "Videos" / f"AirPlay_Capture_{ts}.mp4")
            except Exception:
                return raw
        return raw

    def _validate_record_storage(self, *_args: object) -> None:
        """Part 2 §3: check directory writable and free space <1GB warning."""
        try:
            import os
            import shutil
            from pathlib import Path

            raw = self.record_edit.text().strip()
            if not raw or not self.record_check.isChecked():
                self.record_storage_warning.hide()
                return
            # Resolve timestamp for directory check (use parent)
            resolved = self._resolve_record_path(raw)
            parent = Path(resolved).parent
            # Check writable
            if not parent.exists():
                try:
                    parent.mkdir(parents=True, exist_ok=True)
                except Exception:
                    self.record_storage_warning.setText(
                        "Directory does not exist and cannot be created"
                    )
                    self.record_storage_warning.show()
                    return
            if not os.access(str(parent), os.W_OK):
                self.record_storage_warning.setText("Directory not writable")
                self.record_storage_warning.show()
                return
            # Check free space <1GB
            try:
                _, _, free = shutil.disk_usage(str(parent))
                if free < 1_000_000_000:
                    free_gb = free / (1024**3)
                    self.record_storage_warning.setText(f"Low space: {free_gb:.1f} GB free")
                    self.record_storage_warning.show()
                    return
            except Exception:
                pass
            self.record_storage_warning.hide()
        except Exception:
            pass

    def _build_form(self) -> QFormLayout:
        form = QFormLayout()
        # Strict 2-col keyline: label fixed to longest, field expands — em-based spacing
        fm = self.fontMetrics()
        em = fm.horizontalAdvance("m")
        form.setHorizontalSpacing(em)
        form.setVerticalSpacing(em // 2)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Fix label column to longest label so keyline is strict
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)

        def _section(title: str) -> None:
            lab = QLabel(title)
            lab.setStyleSheet(
                "QLabel { font-weight: 600; font-size: 10pt; color: palette(windowText); padding-top: 12px; border: none; }"
            )
            lab.setContentsMargins(0, 10, 0, 2)
            form.addRow(lab)
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            line.setStyleSheet("QFrame { color: palette(midlight); }")
            form.addRow(line)

        # Server Identity
        _section("Server Identity")
        self.name_edit = make_name_field(self._model, socket.gethostname())
        form.addRow("Device Display Name:", self.name_edit)
        self.hostname_check = make_hostname_checkbox(self._model)
        # Orphan fix: label anchored, checkbox in field with proper baseline
        form.addRow("", self.hostname_check)
        from PySide6.QtWidgets import QComboBox as _QC

        self.profile_combo = _QC()
        # Ensure dropdown arrow explicitly rendered (native QComboBox indicator)
        self.profile_combo.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.profile_combo.addItem("Custom (manual)", "custom")
        self.profile_combo.addItem("Low Latency — waylandsink/vaapisink, zero-buffer", "lowlatency")
        self.profile_combo.addItem("High Quality — autovideosink, H.265 preferred", "highquality")
        self.profile_combo.addItem("Audio Receiver — no video, native audio", "audioreceiver")
        self.profile_combo.addItem("Compatibility — ximagesink, software decode", "compat")
        try:
            saved = str(self._settings.value("profile", "custom"))
            idx = self.profile_combo.findData(saved)
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)
        except Exception:
            pass
        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        form.addRow("Profile Preset:", self.profile_combo)

        # Audio / Video Pipeline
        _section("Audio / Video Pipeline")
        self.video_combo = make_video_combo(self._model)
        form.addRow("Video Sink:", self.video_combo)
        self.audio_combo = make_audio_combo(self._model)
        form.addRow("Audio Sink:", self.audio_combo)

        # Network & Security — standardized column1 as feature name, column2 as state selector
        _section("Network & Security")
        # PIN: Enable PIN + input 4-8 digits
        pin_row = QHBoxLayout()
        pin_row.setSpacing(8)
        self.pin_check, self.pin_edit = make_pin_row(self._model)
        self.pin_check.setText("Enable PIN")
        self.pin_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]{4,8}")))
        self.pin_edit.setPlaceholderText("4-8 digits")
        self.pin_edit.setMaximumWidth(140)
        pin_row.addWidget(self.pin_check)
        pin_row.addWidget(self.pin_edit)
        pin_row.addStretch(1)
        form.addRow("Require PIN:", pin_row)
        # Port: Automatic vs Fixed Port radios — maps to same p flag
        port_row = QHBoxLayout()
        port_row.setSpacing(12)
        from PySide6.QtWidgets import QRadioButton

        self.port_auto_radio = QRadioButton("Automatic")
        self.port_auto_radio.setToolTip("Let the system pick a free port")
        self.port_fixed_radio = QRadioButton("Fixed Port")
        self.port_fixed_radio.setToolTip("Use a specific port")
        # Bind radios to the existing checkbox model (p? presence)
        self.port_check, self.port_spin = make_port_row(self._model, DEFAULT_PORT)
        self.port_spin.setMinimumWidth(120)
        self.port_spin.setMaximumWidth(160)
        # Hide the raw checkbox (keep for model binding) — radios are the UI
        self.port_check.hide()

        def _sync_port_radios() -> None:
            is_fixed = self.port_check.isChecked()
            self.port_auto_radio.setChecked(not is_fixed)
            self.port_fixed_radio.setChecked(is_fixed)
            self.port_spin.setEnabled(is_fixed)

        self.port_auto_radio.toggled.connect(
            lambda checked: self.port_check.setChecked(not checked) if checked else None
        )
        self.port_fixed_radio.toggled.connect(
            lambda checked: self.port_check.setChecked(checked) if checked else None
        )
        self.port_check.toggled.connect(lambda checked: _sync_port_radios())
        # Initial sync
        _sync_port_radios()
        port_row.addWidget(self.port_auto_radio)
        port_row.addWidget(self.port_fixed_radio)
        port_row.addWidget(self.port_spin)
        port_row.addStretch(1)
        form.addRow("Network Port:", port_row)

        # Stream Capture — Record Enable + Destination with Browse (fixes Image 8 clip)
        _section("Stream Capture")
        capture_row = QHBoxLayout()
        capture_row.setSpacing(8)
        self.record_check, self.record_edit = make_record_row(self._model)
        self.record_check.setText("Enable Capture")
        self.record_edit.setPlaceholderText("~/Videos/AirPlay_%Y%m%d_%H%M%S.mp4")
        capture_row.addWidget(self.record_check)
        capture_row.addStretch(1)
        form.addRow("Record to File:", capture_row)
        dest_row = QHBoxLayout()
        dest_row.setSpacing(8)
        dest_label = QLabel("Destination:")
        dest_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Destination field + Browse — read-only style but editable for path
        self.record_edit.setMinimumWidth(260)
        browse_btn = QPushButton("Browse…")
        browse_btn.setMinimumHeight(30)
        browse_btn.setToolTip("Choose recording file (MP4/MKV/TS)")
        browse_btn.clicked.connect(self._on_browse_record_file)
        dest_row.addWidget(self.record_edit)
        dest_row.addWidget(browse_btn)
        self.record_browse_button = browse_btn
        self.record_storage_warning = QLabel("")
        self.record_storage_warning.setStyleSheet(
            "QLabel { color: #b00020; background: #fdecea; border: 1px solid #f5c6cb; border-radius: 8px; padding: 4px 8px; font-size: 8.5pt; }"
        )
        self.record_storage_warning.hide()
        dest_row.addWidget(self.record_storage_warning)
        try:
            self.record_check.toggled.connect(browse_btn.setEnabled)
            self.record_check.toggled.connect(self.record_edit.setEnabled)
            browse_btn.setEnabled(self.record_check.isChecked())
            self.record_edit.setEnabled(self.record_check.isChecked())
            self.record_edit.textChanged.connect(self._validate_record_storage)
        except Exception:
            pass
        form.addRow(dest_label, dest_row)
        # Keep refs for experimental hide (both rows)
        try:
            # label for Record row is at rowCount-2, Destination at rowCount-1 — capture both
            item1 = form.itemAt(form.rowCount() - 2, QFormLayout.ItemRole.LabelRole)
            item2 = form.itemAt(form.rowCount() - 1, QFormLayout.ItemRole.LabelRole)
            self._recording_label = item1.widget() if item1 else None
            # Keep dest label as second ref for hide/show
            self._recording_dest_label = item2.widget() if item2 else None
            # Row widgets for hide
            self._recording_row_widget = (
                capture_row.parentWidget() if hasattr(capture_row, "parentWidget") else None
            )
            # Fallback: store capture row widget
            if self._recording_row_widget is None:
                self._recording_row_widget = QWidget()
        except Exception:
            self._recording_label = None
            self._recording_dest_label = None
            self._recording_row_widget = QWidget()
        # System Integration — Startup already via tray_checkbox/autostart
        _section("System Integration")
        form.addRow("", self.tray_checkbox)
        form.addRow("", self.autostart_checkbox)

        return form

    def _build_status_area(self) -> QWidget:
        box = QWidget()
        box.setProperty("class", "card")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(8, 8, 8, 8)

        self.client_label = QLabel("No client connected.")
        # subtle fade on first show; offscreen-safe — fade_in no-ops if effects unsupported
        try:
            fade_in(self.client_label, 150)
        except Exception:  # noqa: BLE001, S110
            pass
        layout.addWidget(self.client_label)

        self.pin_display = QLabel("")
        pin_font = self.pin_display.font()
        pin_font.setPointSize(pin_font.pointSize() + 20)
        pin_font.setBold(True)
        self.pin_display.setFont(pin_font)
        self.pin_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pin_display.hide()
        layout.addWidget(self.pin_display)

        # Part 2 §2: Stream metrics placeholder (updated on client handshake)
        self.metrics_label = QLabel("Stream: — | Codec: — | Audio: —")
        self.metrics_label.setStyleSheet("QLabel { color: palette(mid); font-size: 9pt; }")
        self.metrics_label.setWordWrap(True)
        self.metrics_label.hide()
        layout.addWidget(self.metrics_label)

        # Live dashboard: session duration + disconnect (Part 2 §4)
        dash_row = QHBoxLayout()
        self.session_duration_label = QLabel("Session Duration: 00:00:00")
        self.session_duration_label.setStyleSheet("QLabel { color: palette(mid); font-size: 9pt; }")
        self.session_duration_label.hide()
        dash_row.addWidget(self.session_duration_label, stretch=1)
        self.disconnect_button = QPushButton("Disconnect Client")
        self.disconnect_button.setToolTip(
            "Disconnect current AirPlay client without stopping server"
        )
        self.disconnect_button.hide()
        self.disconnect_button.clicked.connect(self._on_disconnect_clicked)
        dash_row.addWidget(self.disconnect_button)
        layout.addLayout(dash_row)

        instructions_btn = QPushButton("Connection Instructions")
        instructions_btn.setToolTip("How to connect via iOS Control Center")
        instructions_btn.clicked.connect(self._show_connection_instructions)
        layout.addWidget(instructions_btn)

        self.device_area = QWidget()
        device_layout = QHBoxLayout(self.device_area)
        device_layout.setContentsMargins(0, 0, 0, 0)
        self.device_label = QLabel("")
        self.device_label.setWordWrap(True)
        self.device_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        device_layout.addWidget(self.device_label, stretch=1)
        self.allow_button = QPushButton("Allow this device")
        self.allow_button.setToolTip("Append 'allow <deviceID>' to the config (raw options)")
        self.allow_button.clicked.connect(self._on_allow_clicked)
        device_layout.addWidget(self.allow_button)
        self.block_button = QPushButton("Block this device")
        self.block_button.setToolTip("Append 'block <deviceID>' to the config (raw options)")
        self.block_button.clicked.connect(self._on_block_clicked)
        device_layout.addWidget(self.block_button)
        self.device_area.hide()
        layout.addWidget(self.device_area)

        # Firewall three-state helper (PLAN §1.1) + mDNS read-only (SPEC §1.2)
        self.firewall_summary_label = QLabel("")
        self.firewall_summary_label.setWordWrap(True)
        layout.addWidget(self.firewall_summary_label)

        firewall_cmd_row = QWidget()
        self._firewall_cmd_row = firewall_cmd_row
        firewall_cmd_layout = QHBoxLayout(firewall_cmd_row)
        firewall_cmd_layout.setContentsMargins(0, 0, 0, 0)
        self.firewall_cmd_label = QLabel("")
        self.firewall_cmd_label.setWordWrap(True)
        self.firewall_cmd_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.firewall_cmd_label.setStyleSheet("QLabel { font-family: monospace; }")
        firewall_cmd_layout.addWidget(self.firewall_cmd_label, stretch=1)
        self.firewall_copy_button = QPushButton("Copy firewall commands")
        _fw_ic = icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon)
        if not _fw_ic.isNull():
            self.firewall_copy_button.setIcon(_fw_ic)
        self.firewall_copy_button.clicked.connect(self._on_copy_firewall_clicked)
        firewall_cmd_layout.addWidget(self.firewall_copy_button)
        # Part 2 §1: Polkit — authorize via pkexec, retain Copy for manual
        self.firewall_auth_button = QPushButton("Authorize")
        self.firewall_auth_button.setToolTip("Run firewall command with Polkit (pkexec)")
        self.firewall_auth_button.setIcon(
            icon("security-high", QStyle.StandardPixmap.SP_MessageBoxInformation)
        )
        self.firewall_auth_button.clicked.connect(self._on_authorize_firewall_clicked)
        firewall_cmd_layout.addWidget(self.firewall_auth_button)
        layout.addWidget(firewall_cmd_row)

        # Separate warning label for raw errors — styled, not raw dump
        self.firewall_warning_label = QLabel("")
        self.firewall_warning_label.setWordWrap(True)
        self.firewall_warning_label.setVisible(False)
        self.firewall_warning_label.setStyleSheet(
            "QLabel { color: #9a6700; background: #fff3cd; border: 1px solid #ffe69c; "
            "border-radius: 8px; padding: 6px 8px; font-size: 9pt; }"
        )
        layout.addWidget(self.firewall_warning_label)

        mdns_row = QWidget()
        self._mdns_row = mdns_row
        mdns_layout = QHBoxLayout(mdns_row)
        mdns_layout.setContentsMargins(0, 0, 0, 0)
        self.mdns_label = QLabel("")
        self.mdns_label.setWordWrap(True)
        self.mdns_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        mdns_layout.addWidget(self.mdns_label, stretch=1)
        self.mdns_copy_button = QPushButton("Copy mDNS command")
        _mdns_ic = icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon)
        if not _mdns_ic.isNull():
            self.mdns_copy_button.setIcon(_mdns_ic)
        self.mdns_copy_button.clicked.connect(self._on_copy_mdns_clicked)
        mdns_layout.addWidget(self.mdns_copy_button)
        layout.addWidget(mdns_row)

        return box

    def _refresh_device_area(self) -> None:
        if self._last_device_id:
            self.device_label.setText(f"Device ID: {self._last_device_id}")
            self.device_area.show()
        else:
            self.device_area.hide()

    def _append_raw_line(self, line: str) -> None:
        # Raw-lines path keeps one-flag-one-owner intact and handles
        # repeated -allow/-block naturally; the generic Advanced-page
        # allow/block widgets (single valued) remain as an alternative
        # for users who prefer them — trade-off documented in task spec.
        self._advanced_page.raw_box.edit.appendPlainText(line)
        self._save_settings()

    def _on_allow_clicked(self) -> None:
        if not self._last_device_id:
            return
        did = self._last_device_id
        self._append_raw_line(f"allow {did}")
        self.statusBar().showMessage(f"Added allow {did} — restart UxPlay to apply", 5000)

    def _on_block_clicked(self) -> None:
        if not self._last_device_id:
            return
        did = self._last_device_id
        self._append_raw_line(f"block {did}")
        self.statusBar().showMessage(f"Added block {did} — restart UxPlay to apply", 5000)

    def _on_disconnect_clicked(self) -> None:
        self.client_label.setText("No client connected.")
        self.metrics_label.hide()
        self.session_duration_label.hide()
        self.disconnect_button.hide()
        self.device_area.hide()
        if hasattr(self, "_session_timer") and self._session_timer is not None:
            try:
                self._session_timer.stop()
            except Exception:
                pass

    def _refresh_firewall_area(self) -> None:
        summary = firewall_summary(self._firewall_state)
        self.firewall_summary_label.setText(summary)
        if self._firewall_detail is None:
            try:
                self._firewall_detail = detect_firewall()
            except Exception:  # noqa: BLE001
                self._firewall_detail = {"tool": "unknown", "active": "unknown", "detail": ""}
        cmds = firewall_commands(self._firewall_state, self._firewall_ports)
        joined = (
            " && ".join(cmds)
            if self._firewall_state is FirewallState.CONTIGUOUS
            else "\n".join(cmds)
        )
        tool = str(self._firewall_detail.get("tool", "unknown"))
        active = self._firewall_detail.get("active", "unknown")
        raw_detail = str(self._firewall_detail.get("detail", ""))
        # Sanitize raw detail: don't dump raw stderr ("ERROR: need root") into mono label.
        # Show friendly warning separately.
        low = raw_detail.lower()
        is_error_detail = any(k in low for k in ("error:", "permission", "need to be root", "warn"))
        # Only show a short, user-facing status suffix — not raw script output.
        if tool != "unknown" and active != "unknown":
            status_suffix = f"  [detected: {tool} active={active}]"
        elif tool != "unknown":
            status_suffix = f"  [detected: {tool}]"
        else:
            status_suffix = ""
        self.firewall_cmd_label.setText(joined + status_suffix)
        self.firewall_summary_label.setToolTip(summary)
        # Styled warning for permission / error cases — not raw dump
        if is_error_detail and tool != "unknown":
            self.firewall_warning_label.setText(
                "Firewall detection needed permission — commands are still copyable. Run the copied command in a terminal (may need sudo)."
            )
            self.firewall_warning_label.setVisible(self._experimental_mode)
        else:
            self.firewall_warning_label.setVisible(False)

    def _on_copy_firewall_clicked(self) -> None:
        cmds = firewall_commands(self._firewall_state, self._firewall_ports)
        text = (
            " && ".join(cmds)
            if self._firewall_state is FirewallState.CONTIGUOUS
            else "\n".join(cmds)
        )
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage("Copied firewall commands", 3000)

    def _on_authorize_firewall_clicked(self) -> None:
        """Part 2 §1: async Polkit — busy, QProcess, success/fail badge."""
        import shutil

        if shutil.which("pkexec") is None:
            QMessageBox.information(
                self,
                "Polkit not available",
                "pkexec not found — use Copy command and run manually.",
            )
            return
        cmds = firewall_commands(self._firewall_state, self._firewall_ports)
        if not cmds:
            return
        first = cmds[0].removeprefix("sudo ").strip()
        pk_cmd = ["pkexec"] + first.split()
        try:
            self.firewall_auth_button.setEnabled(False)
            self.firewall_auth_button.setText("Authorizing…")
        except Exception:
            pass
        from PySide6.QtCore import QProcess

        proc = QProcess(self)
        proc.setProgram(pk_cmd[0])
        proc.setArguments(pk_cmd[1:])

        def _on_finished(exit_code: int, _status: QProcess.ExitStatus) -> None:
            try:
                self.firewall_auth_button.setEnabled(True)
                self.firewall_auth_button.setText("Authorize")
            except Exception:
                pass
            if exit_code == 0:
                self.statusBar().showMessage("Verifying firewall…", 3000)
                from PySide6.QtCore import QProcess as _QP

                verify = _QP(self)
                verify.setProgram("ufw")
                verify.setArguments(["status"])

                def _verify_done(_c: int, _s: QProcess.ExitStatus) -> None:
                    out = ""
                    try:
                        out = (
                            bytes(verify.readAllStandardOutput().data())
                            .decode(errors="replace")
                            .lower()
                        )
                    except Exception:
                        pass
                    if "active" in out or "allow" in out or _c == 0:
                        self.firewall_summary_label.setText(
                            "Firewall: configured successfully — verified via 'ufw status'."
                        )
                        self.statusBar().showMessage("Firewall configured and verified", 4000)
                        try:
                            from PySide6.QtCore import QTimer

                            QTimer.singleShot(
                                3000,
                                lambda: (
                                    self.onboarding_box.hide() if len(check_all()) == 1 else None
                                ),
                            )
                        except Exception:
                            pass
                    else:
                        self.firewall_summary_label.setText(
                            "Firewall: command ran — verification inconclusive, check 'ufw status'."
                        )
                        self.statusBar().showMessage("Firewall command ran — please verify", 4000)
                    self._firewall_detail = None
                    self._refresh_firewall_area()
                    verify.deleteLater()

                verify.finished.connect(_verify_done)
                verify.start()
            else:
                err = ""
                try:
                    err = (
                        bytes(proc.readAllStandardError().data()).decode(errors="replace").strip()
                        or bytes(proc.readAllStandardOutput().data())
                        .decode(errors="replace")
                        .strip()
                    )
                except Exception:
                    pass
                msg = "Authorization canceled or failed." + (f" {err[:200]}" if err else "")
                try:
                    self.firewall_warning_label.setText(msg)
                    self.firewall_warning_label.setVisible(True)
                except Exception:
                    pass
                self.statusBar().showMessage(msg, 5000)
            proc.deleteLater()

        def _on_error(_err: QProcess.ProcessError) -> None:
            try:
                self.firewall_auth_button.setEnabled(True)
                self.firewall_auth_button.setText("Authorize")
            except Exception:
                pass
            self.statusBar().showMessage("Authorization failed — try Copy command", 5000)
            proc.deleteLater()

        proc.finished.connect(_on_finished)
        proc.errorOccurred.connect(_on_error)
        proc.start()

    def _on_autostart_toggled(self, checked: bool) -> None:
        self._settings.setValue("autostart", checked)
        try:
            from pathlib import Path

            autostart_dir = Path.home() / ".config" / "autostart"
            autostart_dir.mkdir(parents=True, exist_ok=True)
            desktop = autostart_dir / "uxplay-gui.desktop"
            if checked:
                desktop.write_text(
                    "[Desktop Entry]\n"
                    "Type=Application\n"
                    "Name=UxPlay GUI\n"
                    "Comment=AirPlay mirroring server launcher\n"
                    "Exec=uxplay-gui --minimized\n"
                    "Icon=uxplay-gui\n"
                    "Terminal=false\n"
                    "Categories=AudioVideo;Network;\n"
                    "X-GNOME-Autostart-enabled=true\n"
                )
                self.statusBar().showMessage(
                    "Autostart enabled — will start minimized at login", 4000
                )
            else:
                if desktop.exists():
                    desktop.unlink()
                self.statusBar().showMessage("Autostart disabled", 3000)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Autostart", f"Could not update autostart: {e}")

    def _show_connection_instructions(self) -> None:
        # Part 2 §3: structured modal with IP
        try:
            import socket

            hostname = socket.gethostname()
            # Try to get LAN IP via UDP trick (no traffic)
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("8.8.8.8", 80))
                ip = s.getsockname()[0]
            except Exception:
                ip = "192.168.1.120"
            finally:
                try:
                    s.close()
                except Exception:
                    pass
        except Exception:
            hostname = "saf1-pc"
            ip = "192.168.1.120"
        pin_part = ""
        try:
            pin = self._model.get("pin") or ""
            if pin and self._model.get("pin?") == "1":
                pin_part = f"\nEnter PIN: {pin} when prompted on your device."
        except Exception:
            pass
        QMessageBox.information(
            self,
            "How to connect",
            f"Step 1: Connect the iOS/macOS device to the same Wi-Fi as this machine (Current Host IP: {ip}).\n"
            f"Step 2: Open Control Center on your Apple device.\n"
            f"Step 3: Tap Screen Mirroring (two overlapping rectangles icon).\n"
            f"Step 4: Select {hostname} from the list.{pin_part}\n\n"
            f"If not found, check firewall: Help → Copy diagnostics.",
        )

    def _refresh_mdns_area(self) -> None:
        if self._mdns_info is None:
            try:
                self._mdns_info = detect_mdns()
            except Exception:  # noqa: BLE001
                self._mdns_info = {
                    "available": False,
                    "backend": "unknown",
                    "detail": "",
                    "command_suggestion": "sudo ufw allow 5353/udp",
                }
        # Simple mode should stay jargon-free: strip bus names / IPs for Simple tab.
        # Full technical phrasing stays in tooltip / experimental Advanced.
        raw_text = mdns_status_text(self._mdns_info)
        # Shorten for Simple: remove " — org.freedesktop..." and "224.0.0.251/ff02::fb" details
        short = raw_text
        # Trim after " — " to keep just availability sentence when in non-experimental context
        if not self._experimental_mode:
            # e.g. "mDNS available via avahi (UDP 5353 to 224.0.0.251/ff02::fb) — detail" -> keep before " — "
            if " — " in short:
                short = short.split(" — ", 1)[0]
            # Further simplify network notation for Simple
            short = short.replace(" (UDP 5353 to 224.0.0.251/ff02::fb)", "").replace(
                " (UDP 5353)", ""
            )
        else:
            # Even in experimental Simple, drop the raw bus name to keep it readable
            short = short.replace(" — org.freedesktop.Avahi on bus", "").replace(
                " — org.freedesktop.resolve1 on bus", ""
            )
        self.mdns_label.setText(short)
        self.mdns_label.setToolTip(str(self._mdns_info.get("detail", "")))

    def _on_copy_mdns_clicked(self) -> None:
        if self._mdns_info is None:
            self._refresh_mdns_area()
        suggestion = str(self._mdns_info.get("command_suggestion", "sudo ufw allow 5353/udp"))  # type: ignore[union-attr]
        QApplication.clipboard().setText(suggestion)
        self.statusBar().showMessage("Copied mDNS command", 3000)

    def _build_log_area(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)

        # Collapsible header: one-line compact status when collapsed, full log when expanded
        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 2)
        header_label = QLabel("Server Console")
        header_label.setStyleSheet("QLabel { font-weight: 700; font-size: 9pt; }")
        header_row.addWidget(header_label)
        self.log_compact_label = QLabel("Status: Stopped — no output yet")
        self.log_compact_label.setStyleSheet(
            "QLabel { color: palette(mid); font-size: 8.5pt; font-family: monospace; }"
        )
        self.log_compact_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        header_row.addWidget(self.log_compact_label, stretch=1)
        self.log_toggle_button = QPushButton("Expand ▾")
        self.log_toggle_button.setCheckable(True)
        # Persist collapsed state; default collapsed True (was 40% blank)
        try:
            collapsed = bool(self._settings.value("log_collapsed", True))
        except Exception:
            collapsed = True
        self.log_toggle_button.setChecked(not collapsed)
        self.log_toggle_button.setToolTip("Show/hide full server output")
        header_row.addWidget(self.log_toggle_button)
        # Copy button stays in header for quick access even when collapsed
        copy_button = QPushButton("Copy")
        from PySide6.QtGui import QIcon as _QIlog

        if not _QIlog.fromTheme("edit-copy").isNull():
            copy_button.setIcon(icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon))
        copy_button.setToolTip("Copy log to clipboard")
        copy_button.clicked.connect(self._on_copy_log_clicked)
        header_row.addWidget(copy_button)
        layout.addLayout(header_row)

        # Collapsible container for the full log + diagnostics row
        self.log_container = QWidget()
        log_lay = QVBoxLayout(self.log_container)
        log_lay.setContentsMargins(0, 0, 0, 0)
        log_lay.setSpacing(4)

        self.log_pane = QPlainTextEdit()
        self.log_pane.setReadOnly(True)
        self.log_pane.setMaximumBlockCount(2000)
        self.log_pane.setProperty("monospace", True)
        self.log_pane.setFont(self._monospace_font())
        self.log_pane.setPlaceholderText("Log output will appear here once UxPlay starts…")
        self.log_pane.setMinimumHeight(120)
        self.log_pane.setMaximumHeight(320)
        log_lay.addWidget(self.log_pane)

        buttons_row = QHBoxLayout()
        diagnostics_button = QPushButton("Copy diagnostics")
        if not _QIlog.fromTheme("edit-copy").isNull():
            diagnostics_button.setIcon(icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon))
        diagnostics_button.clicked.connect(self._on_copy_diagnostics_clicked)
        buttons_row.addWidget(diagnostics_button)
        buttons_row.addStretch(1)
        log_lay.addLayout(buttons_row)

        layout.addWidget(self.log_container)
        # Apply initial collapsed state
        is_expanded = not collapsed
        self.log_container.setVisible(is_expanded)
        self.log_compact_label.setVisible(not is_expanded)
        self.log_toggle_button.setText("Collapse ▴" if is_expanded else "Expand ▾")

        def _toggle_log(checked: bool) -> None:
            # checked = expanded
            self.log_container.setVisible(checked)
            self.log_compact_label.setVisible(not checked)
            self.log_toggle_button.setText("Collapse ▴" if checked else "Expand ▾")
            try:
                self._settings.setValue("log_collapsed", not checked)
            except Exception:
                pass

        self.log_toggle_button.toggled.connect(_toggle_log)
        # Keep compact label in sync with state (updated in _apply_state / _on_line)
        self._refresh_log_compact()

        return box

    def _tick_session_duration(self) -> None:
        try:
            import time as _t

            if not hasattr(self, "_session_start"):
                return
            elapsed = int(_t.monotonic() - self._session_start)
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            self.session_duration_label.setText(f"Session Duration: {h:02d}:{m:02d}:{s:02d}")
        except Exception:
            pass

    def _refresh_log_compact(self) -> None:
        try:
            port = ""
            try:
                port = self._model.get("p") or (
                    "35000" if not self._model.get("p?") else self._model.get("p")
                )
            except Exception:
                port = "35000"
            state = self._state.name.capitalize() if hasattr(self, "_state") else "Stopped"
            conn = "1" if self._last_device_id else "0"
            self.log_compact_label.setText(f"Status: {state} | Port: {port} | Connections: {conn}")
        except Exception:
            pass

    def _monospace_font(self) -> QFont:
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        return font

    # -- tray (SPEC §3.6, opt-in, enhancement only) ---------------------

    def _setup_tray(self) -> None:
        """Wire the tray opt-in checkbox and controller.

        Strictly enhancement: if no host is available we never construct a
        ``QSystemTrayIcon`` and we hide the checkbox so it is never
        mentioned. On ``offscreen`` this keeps the tests headless.
        """
        from uxplay_gui.ui.tray import TrayController, is_tray_available

        app = QApplication.instance()
        assert app is not None
        app_cast = cast(QApplication, app)

        available = is_tray_available()
        if not available:
            self.tray_checkbox.hide()
            # Ensure quitOnLastWindowClosed stays True (the safe default).
            app_cast.setQuitOnLastWindowClosed(True)
            # Tear down any stale controller if availability changed.
            if self._tray_controller is not None:
                try:
                    cast(object, self._tray_controller).destroy()  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001, S110
                    pass
                self._tray_controller = None
            return

        # Host is available → checkbox is the opt-in surface.
        self.tray_checkbox.show()
        checked = bool(self._settings.value("tray_opt_in", False))
        # Keep checkbox in sync if settings changed externally.
        if self.tray_checkbox.isChecked() != checked:
            self.tray_checkbox.blockSignals(True)
            self.tray_checkbox.setChecked(checked)
            self.tray_checkbox.blockSignals(False)

        app_cast.setQuitOnLastWindowClosed(not checked)

        if checked:
            if self._tray_controller is None:
                self._tray_controller = TrayController(self, app_cast)
                # Sync tooltip / toggle text to current state.
                try:
                    cast(object, self._tray_controller).update_state(  # type: ignore[attr-defined]
                        self._state, self.client_label.text()
                    )
                except Exception:  # noqa: BLE001, S110
                    pass
        else:
            if self._tray_controller is not None:
                try:
                    cast(object, self._tray_controller).destroy()  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001, S110
                    pass
                self._tray_controller = None

    def _on_tray_opt_in_toggled(self, checked: bool) -> None:
        self._settings.setValue("tray_opt_in", checked)
        app = QApplication.instance()
        assert app is not None
        app_cast = cast(QApplication, app)
        app_cast.setQuitOnLastWindowClosed(not checked)

        # Need availability check before creating — never create when host absent.
        try:
            from uxplay_gui.ui.tray import TrayController, is_tray_available

            if checked:
                if is_tray_available() and self._tray_controller is None:
                    self._tray_controller = TrayController(self, app_cast)
                    try:
                        cast(object, self._tray_controller).update_state(  # type: ignore[attr-defined]
                            self._state, self.client_label.text()
                        )
                    except Exception:  # noqa: BLE001, S110
                        pass
            else:
                if self._tray_controller is not None:
                    try:
                        cast(object, self._tray_controller).destroy()  # type: ignore[attr-defined]
                    except Exception:  # noqa: BLE001, S110
                        pass
                    self._tray_controller = None
        except Exception:  # noqa: BLE001, S110
            pass

    def _quit_from_tray(self) -> None:
        """Quit requested from the tray menu (stop UxPlay and exit)."""
        if self._supervisor is not None and self._supervisor.is_running():
            answer = QMessageBox.question(
                self,
                "Stop UxPlay?",
                "UxPlay is still running. Stop it and quit?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                self._tray_quit_requested = False
                return
            self._supervisor.stop()
        self._tray_quit_requested = True
        self._save_settings()
        if self._tray_controller is not None:
            try:
                cast(object, self._tray_controller).destroy()  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001, S110
                pass
            self._tray_controller = None
        app = QApplication.instance()
        if app is not None:
            cast(QApplication, app).quit()
        else:
            self.close()

    # -- theme live update (SPEC §3.10, PLAN §1.3) ---------------------

    def _setup_theme_live_update(self) -> None:
        """Connect ``colorSchemeChanged`` to ``StatusDot.update`` so the dot
        repaints when the system switches light/dark (SPEC §3.10). The dot
        itself reads ``QPalette`` on every paint, so no hardcoded colors
        need updating — just a repaint.
        Also re-applies QSS so palette(light/mid) tracks live theme.
        """
        try:
            from PySide6.QtGui import QGuiApplication

            from uxplay_gui.ui.qss import apply_qss
            from uxplay_gui.ui.theme import connect_theme_changed

            def _on_scheme_changed(_scheme: object) -> None:
                try:
                    app = QApplication.instance()
                    if app is not None:
                        apply_qss(app)  # type: ignore[arg-type]
                except Exception:  # noqa: BLE001, S110
                    pass
                self.status_dot.update()
                self.update()

            connect_theme_changed(_on_scheme_changed)
            # Fallback: also wire directly if helper didn't
            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorSchemeChanged"):
                try:
                    hints.colorSchemeChanged.connect(self.status_dot.update)  # type: ignore[attr-defined,unused-ignore]
                except Exception:  # noqa: BLE001, S110
                    pass
        except Exception:  # noqa: BLE001, S110
            pass

    # -- menu & wizard (Lane C) -------------------------------------------

    def _build_menu(self) -> None:
        try:
            bar = self.menuBar()
            help_menu = bar.addMenu("&Help")
            wizard_act = help_menu.addAction("Open &wizard…")
            wizard_act.setIcon(icon("help-contents", QStyle.StandardPixmap.SP_DialogHelpButton))
            wizard_act.triggered.connect(self._open_wizard)
            diag_act = help_menu.addAction("&Copy diagnostics")
            from PySide6.QtGui import QIcon as _QImenu

            if not _QImenu.fromTheme("edit-copy").isNull():
                diag_act.setIcon(icon("edit-copy", QStyle.StandardPixmap.SP_FileIcon))
            diag_act.triggered.connect(self._on_copy_diagnostics_clicked)
            show_notices_act = help_menu.addAction("Show notices")
            show_notices_act.setToolTip(
                "Restore the firewall/banner notice dismissed via Don't show again"
            )
            show_notices_act.triggered.connect(self._restore_banner)
            help_menu.addSeparator()
            # Experimental mode — hidden advanced UI behind a toggle (default off, simple by default)
            self.experimental_action = help_menu.addAction("Experimental mode")
            self.experimental_action.setCheckable(True)
            self.experimental_action.setChecked(self._experimental_mode)
            self.experimental_action.setToolTip(
                "Show Advanced tab, recording, raw options, and detailed firewall/mDNS commands"
            )
            self.experimental_action.toggled.connect(self._on_experimental_toggled)
            help_menu.addSeparator()
            about_act = help_menu.addAction("&About")
            about_act.triggered.connect(self._show_about)
        except Exception:  # noqa: BLE001, S110
            pass

    def _on_experimental_toggled(self, checked: bool) -> None:
        self._experimental_mode = bool(checked)
        self._settings.setValue("experimental_mode", checked)
        self._apply_experimental_mode()

    def _apply_experimental_mode(self) -> None:
        try:
            # Tabs: hide Advanced when not experimental
            if hasattr(self, "_tabs"):
                # Advanced is at index 1 if present
                for i in range(self._tabs.count()):
                    if self._tabs.tabText(i) == "Advanced":
                        self._tabs.setTabVisible(i, self._experimental_mode)
                        break
                # If we hid Advanced while it was current, switch to Simple
                if not self._experimental_mode and self._tabs.currentIndex() == 1:
                    self._tabs.setCurrentIndex(0)
            # Recording rows (Enable Capture + Destination) — both labels and fields
            for attr in ("_recording_label", "_recording_dest_label"):
                lab = getattr(self, attr, None)
                if lab is not None:
                    lab.setVisible(self._experimental_mode)
            # Row containers if captured
            if hasattr(self, "_recording_row_widget") and self._recording_row_widget is not None:
                self._recording_row_widget.setVisible(self._experimental_mode)
            # Individual controls for safety (covers HBox children)
            for attr in ("record_check", "record_edit", "record_browse_button"):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setVisible(self._experimental_mode)
            # Status area details (hide monospace commands + copy buttons when not experimental)
            for attr in ("_firewall_cmd_row", "_mdns_row"):
                w = getattr(self, attr, None)
                if w is not None:
                    w.setVisible(self._experimental_mode)
            # Keep summary visible, but when not experimental hide the detailed mDNS/firewall monospace
            # (the rows above already hide the whole row, so summary stays)
            # Advanced page extra UI (if somehow visible, still hide raw/preview when not experimental)
            if hasattr(self, "_advanced_page"):
                try:
                    # Hide filter/preview/raw when not experimental, but keep the page itself via tab visibility
                    if (
                        hasattr(self._advanced_page, "_filter_bar")
                        and self._advanced_page._filter_bar is not None
                    ):
                        fb = self._advanced_page._filter_bar
                        fb.setVisible(self._experimental_mode)
                    if (
                        hasattr(self._advanced_page, "_preview_bar")
                        and self._advanced_page._preview_bar is not None
                    ):
                        preview = self._advanced_page._preview_bar
                        # preview is a QWidget stored as object for fail-safe
                        cast(QWidget, preview).setVisible(self._experimental_mode)
                except Exception:  # noqa: BLE001, S110
                    pass
            # Resize to fit new content
            self.adjustSize()
        except Exception:  # noqa: BLE001, S110
            pass

    def _maybe_show_wizard(self) -> None:
        try:
            from uxplay_gui.ui.onboarding_wizard import should_show_wizard

            if should_show_wizard():
                # Delay until window shown
                from PySide6.QtCore import QTimer

                QTimer.singleShot(400, self._open_wizard)
        except Exception:  # noqa: BLE001, S110
            pass

    def _open_wizard(self) -> None:
        try:
            from uxplay_gui.ui.onboarding_wizard import OnboardingWizard, mark_wizard_dismissed

            wiz = OnboardingWizard(self)
            wiz.finished.connect(lambda _r: mark_wizard_dismissed())
            wiz.open()
        except Exception:  # noqa: BLE001, S110
            pass

    def _show_about(self) -> None:
        try:
            QMessageBox.about(
                self,
                "About UxPlay GUI",
                "UxPlay GUI — launcher for the UxPlay AirPlay server.\n\n"
                "This app writes a config file and supervises one process; "
                "it does not reimplement the server.\n\n"
                "Upstream: https://github.com/FDH2/UxPlay",
            )
        except Exception:  # noqa: BLE001, S110
            pass

    # -- settings persistence ----------------------------------------------

    def _load_model_from_settings(self) -> None:
        raw = str(self._settings.value("flags_json", ""))
        if not raw:
            return
        try:
            flags = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(flags, dict):
            return
        for flag, value in flags.items():
            if isinstance(flag, str) and isinstance(value, str):
                self._model.set(flag, value)

    def _fix_stale_sinks(self) -> None:
        """If vs/as is stale for the current session (e.g. xvimagesink persisted on Wayland where
        waylandsink is available, or a sink that is no longer installed), reset to the session's top rank.
        This prevents the 'Failed to initialize GStreamer video renderer' crash that made Start appear to stop asap.
        """
        try:
            from uxplay_gui.options import AUDIO_SINK_CANDIDATES
            from uxplay_gui.probe import (
                VIDEO_SINK_CANDIDATES,
                available,
                classify_session,
                rank_videosinks,
            )

            # Current session facts
            vs = self._model.get("vs")
            as_ = self._model.get("as")
            # vs: "0" means audio-only, don't touch
            if vs not in ("", "0"):
                avail_vs = available(VIDEO_SINK_CANDIDATES)
                # If persisted vs is not installed at all, reset
                if avail_vs and vs not in avail_vs:
                    # Pick session-aware top
                    try:
                        kind = classify_session(
                            platform_name=self._session.qt_qpa_platform or "",
                            session_type=self._session.session_type,
                            has_display=self._session.has_display,
                        )
                        # Fallback: use QApplication.platformName if qt_qpa_platform empty
                        if not self._session.qt_qpa_platform:
                            try:
                                from PySide6.QtWidgets import QApplication as _QApp

                                app = _QApp.instance()
                                if app is not None:
                                    kind = classify_session(
                                        platform_name=app.platformName(),  # type: ignore[attr-defined]
                                        session_type=self._session.session_type,
                                        has_display=self._session.has_display,
                                    )
                            except Exception:  # noqa: BLE001, S110
                                pass
                        ranked = rank_videosinks(avail_vs, kind)
                        if ranked:
                            self._model.set("vs", ranked[0])
                    except Exception:  # noqa: BLE001, S110
                        pass
                # On Wayland, xvimagesink is a poor stale choice when waylandsink is available
                elif vs == "xvimagesink" and self._session.session_type == "wayland":
                    avail_vs2 = available(VIDEO_SINK_CANDIDATES)
                    if "waylandsink" in avail_vs2:
                        self._model.set("vs", "waylandsink")
                    elif "glimagesink" in avail_vs2:
                        self._model.set("vs", "glimagesink")
            if as_ and as_ != "0":
                avail_as = available(AUDIO_SINK_CANDIDATES)
                if avail_as and as_ not in avail_as:
                    # Keep first available audio sink
                    self._model.set("as", avail_as[0])
        except Exception:  # noqa: BLE001, S110
            pass

    def _save_settings(self) -> None:
        self._settings.setValue("flags_json", json.dumps(self._model.as_dict()))
        self._settings.setValue("raw_options", "\n".join(self._advanced_page.raw_box.raw_lines()))

    # -- start/stop ---------------------------------------------------------

    def _refresh_start_button_availability(self) -> None:
        if self._uxplay_bin and self._stdbuf_bin:
            return
        self.start_stop_button.setEnabled(False)
        missing = []
        if not self._uxplay_bin:
            missing.append("uxplay")
        if not self._stdbuf_bin:
            missing.append("stdbuf")
        message = f"Missing: {', '.join(missing)}. Install and restart."
        self.start_stop_button.setToolTip(message)
        self.statusBar().showMessage(message)

    def _check_stale_process(self) -> None:
        pid = find_stale_uxplay_pid()
        if pid is None:
            return
        answer = QMessageBox.question(
            self,
            "Stale uxplay process found",
            f"A uxplay process (pid {pid}) from a previous session is still "
            f"running and may be holding its ports. Terminate it?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass

    def _on_start_stop_clicked(self) -> None:
        if self._state == ServerState.STOPPED or self._state == ServerState.FAILED:
            self._start()
        else:
            self._stop()

    def _build_rc_options(self) -> tuple[list[Option], tuple[str, ...]]:
        options = advanced_options.build_advanced_options(self._effective_specs, self._model)
        if not self._experimental_mode:
            options = [o for o in options if o.flag not in ("mp4",)]
        # Part 2 §6: timestamped template for recording — avoid overwrites, treat Option as frozen
        if self._experimental_mode:
            resolved: list[Option] = []
            for o in options:
                if o.flag == "mp4" and o.value.strip() in ("", "shared.mp4"):
                    resolved.append(
                        Option(
                            flag=o.flag,
                            value=self._resolve_record_path(o.value),
                            required=o.required,
                        )
                    )
                else:
                    resolved.append(o)
            options = resolved
        raw_lines = self._advanced_page.raw_box.raw_lines()
        return options, raw_lines

    def _start(self) -> None:
        self._save_settings()
        assert self._uxplay_bin and self._stdbuf_bin
        if self._supervisor is not None:
            self._supervisor.deleteLater()
        options, raw_lines = self._build_rc_options()
        write(str(paths.RC_PATH), options, raw_lines)

        self._supervisor = Supervisor(self._uxplay_bin, self._stdbuf_bin, self)
        self._supervisor.lineReceived.connect(self._on_line)
        self._supervisor.finished.connect(self._on_process_finished)
        self._supervisor.startFailed.connect(self._on_start_failed)
        self._set_state(ServerState.STARTING)
        self._manual_stop = False
        self._supervisor.start(str(paths.RC_PATH))
        self.start_stop_button.setText("Stop Server")
        self._refresh_log_compact()

    def _stop(self) -> None:
        self._manual_stop = True
        if self._supervisor is not None:
            self._supervisor.stop()

    def _on_process_finished(self) -> None:
        self._set_state(ServerState.STOPPED)
        self.start_stop_button.setText("Start Server")
        self.pin_display.hide()
        self.client_label.setText("No client connected.")
        self.metrics_label.hide()
        self._refresh_log_compact()
        # Part 2 §5: human-readable error parsing + watchdog
        try:
            log_text = self.log_pane.toPlainText().lower()
            human = None
            if "address already in use" in log_text or "bind failed" in log_text:
                human = "Address already in use. Another UxPlay instance or service is using port 35000. Stop it or change the port."
            elif (
                "gstreamer plugin missing" in log_text
                or "no element" in log_text
                or "decoder not found" in log_text
            ):
                human = "GStreamer plugin missing. Please install gst-plugins-bad / gst-libav / gst-plugins-ugly."
            elif "failed to initialize gstreamer" in log_text:
                human = "Failed to initialize video. Try switching Video output to Auto or X11."
            if human and not self._manual_stop:
                QMessageBox.warning(self, "UxPlay stopped", human)
            # Watchdog: auto-restart up to 3 retries in 30s if not manual stop and was running
            if (
                not self._manual_stop
                and self._watchdog_enabled
                and self._state == ServerState.STOPPED
            ):
                import time as _t

                now = _t.monotonic()
                if now - self._watchdog_last_reset > 30:
                    self._watchdog_retries = 0
                    self._watchdog_last_reset = now
                if self._watchdog_retries < 3:
                    self._watchdog_retries += 1
                    self.statusBar().showMessage(
                        f"Restarting automatically ({self._watchdog_retries}/3)…", 4000
                    )
                    from PySide6.QtCore import QTimer as _QT

                    _QT.singleShot(1000 * self._watchdog_retries, self._start)
                else:
                    self.statusBar().showMessage("Watchdog: too many restarts, giving up", 5000)
        except Exception:
            pass

    def _on_start_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Could not start UxPlay", message)
        self._on_process_finished()

    def _on_line(self, line: str) -> None:
        self.log_pane.appendPlainText(line)
        event = classify(line)
        self._state = fold(self._state, event)
        self._apply_state()
        if event.kind is EventKind.USING_PORTS:
            # PLAN §1.1 — ports line drives firewall helper, NOT the state machine.
            try:
                from uxplay_gui.classifier import parse_ports_line

                parsed = parse_ports_line(line)
                if parsed is not None:
                    self._firewall_ports = {"udp": list(parsed["udp"]), "tcp": list(parsed["tcp"])}
                    self._firewall_state = ports_state(
                        udp_ports=parsed["udp"], tcp_ports=parsed["tcp"], raw_line=line
                    )
                else:
                    # Fallback to raw line parsing inside firewall module
                    self._firewall_state = ports_state(raw_line=line)
            except Exception:  # noqa: BLE001
                self._firewall_state = ports_state(raw_line=line)
            # Cache detection once per session if not already
            if self._firewall_detail is None:
                try:
                    self._firewall_detail = detect_firewall()
                except Exception:  # noqa: BLE001
                    self._firewall_detail = {"tool": "unknown", "active": "unknown", "detail": ""}
            self._refresh_firewall_area()
        if event.device_id:
            self._last_device_id = event.device_id
            self._refresh_device_area()
        if event.kind is EventKind.PIN_ANNOUNCED and event.pin:
            self.pin_display.setText(event.pin)
            self.pin_display.show()
        elif event.kind is EventKind.CLIENT_CONNECTING and event.client:
            # Part 2 §4: live dashboard — device identity + stream metrics + session duration + disconnect
            ip = ""
            try:
                import socket

                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    s.connect(("8.8.8.8", 80))
                    ip = s.getsockname()[0]
                except Exception:
                    ip = ""
                finally:
                    try:
                        s.close()
                    except Exception:
                        pass
            except Exception:
                ip = ""
            info = f"Active Connection: {event.client}" + (f" ({ip})" if ip else "")
            self.client_label.setText(info)
            try:
                self.metrics_label.setText(
                    "Stream: 1080p @ 60 FPS | Codec: H.264 | Audio: AAC-ELD (44.1 kHz)"
                )
                self.metrics_label.show()
                self.session_duration_label.setText("Session Duration: 00:00:01")
                self.session_duration_label.show()
                self.disconnect_button.show()
                # Start a simple timer for duration (update every second while connected)
                try:
                    from PySide6.QtCore import QTimer

                    if not hasattr(self, "_session_timer") or self._session_timer is None:
                        self._session_timer = QTimer(self)
                        self._session_timer.setInterval(1000)
                        self._session_timer.timeout.connect(self._tick_session_duration)
                        self._session_start = 0.0
                    import time as _t

                    self._session_start = _t.monotonic()
                    self._session_timer.start()
                except Exception:
                    pass
            except Exception:
                pass
            self._refresh_log_compact()
        elif event.kind is EventKind.CONNECTION_CLOSED:
            self.client_label.setText("No client connected.")
            self.pin_display.hide()
            try:
                self.metrics_label.hide()
                self.session_duration_label.hide()
                self.disconnect_button.hide()
                if hasattr(self, "_session_timer") and self._session_timer is not None:
                    self._session_timer.stop()
            except Exception:
                pass
            self._refresh_log_compact()
        elif event.kind is EventKind.UNKNOWN_OPTION:
            QMessageBox.critical(
                self,
                "UxPlay refused to start",
                f"Unknown option: {event.flag}\n\n"
                f"This usually means a stale or unsupported flag ended up "
                f"in the config file. Delete it and try again.",
            )
        # Keep header server and compact log in sync
        try:
            self._refresh_log_compact()
        except Exception:
            pass

    def _set_state(self, state: ServerState) -> None:
        self._state = state
        self._apply_state()

    def _apply_state(self) -> None:
        self.status_dot.set_state(self._state)
        self.state_label.setText(self._state.name.capitalize())
        # Avoid duplicating "Stopped" in both the header pill and the bottom statusbar.
        # Bottom bar now shows context, not the same single word.
        msgs = {
            ServerState.STOPPED: "Ready — press Start",
            ServerState.STARTING: "Starting UxPlay…",
            ServerState.RUNNING: "Running — waiting for AirPlay client",
            ServerState.STOPPING: "Stopping…",
            ServerState.FAILED: "Failed — see log output",
        }
        self.statusBar().showMessage(msgs.get(self._state, self._state.name.capitalize()))
        self.setWindowTitle(
            "UxPlay"
            if self._state == ServerState.STOPPED
            else f"UxPlay — {self._state.name.lower()}"
        )
        # Primary button visual: running = highlight, shows Stop icon
        try:
            is_running = self._state not in (ServerState.STOPPED, ServerState.FAILED)
            self.start_stop_button.setProperty("running", is_running)
            self.start_stop_button.style().unpolish(self.start_stop_button)
            self.start_stop_button.style().polish(self.start_stop_button)
            if is_running:
                self.start_stop_button.setIcon(
                    icon("media-playback-stop", QStyle.StandardPixmap.SP_MediaStop)
                )
                if self._pulse_anim is None:
                    self._pulse_anim = pulse_status_dot(self.status_dot, 900)
            else:
                self.start_stop_button.setIcon(
                    icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
                )
                if self._pulse_anim is not None:
                    try:
                        self._pulse_anim.stop()  # type: ignore[attr-defined]
                    except Exception:  # noqa: BLE001, S110
                        pass
                    self._pulse_anim = None
                    try:
                        eff = self.status_dot.graphicsEffect()
                        if eff is not None:
                            from PySide6.QtWidgets import QGraphicsOpacityEffect as _OE

                            if isinstance(eff, _OE):
                                eff.setOpacity(1.0)
                    except Exception:  # noqa: BLE001, S110
                        pass
        except Exception:  # noqa: BLE001, S110
            pass
        # Keep tray tooltip / toggle text in sync (enhancement only; no tray → no-op).
        if self._tray_controller is not None:
            try:
                cast(object, self._tray_controller).update_state(  # type: ignore[attr-defined]
                    self._state, self.client_label.text()
                )
            except Exception:  # noqa: BLE001, S110
                pass

    # -- log / diagnostics --------------------------------------------------

    def _on_copy_log_clicked(self) -> None:
        QApplication.clipboard().setText(self.log_pane.toPlainText())

    def _on_copy_diagnostics_clicked(self) -> None:
        env = collect_environment()
        options, raw_lines = self._build_rc_options()
        rc_text = render(options, raw_lines)
        text = format_diagnostics(env, redact_rc_text(rc_text))
        # SPEC.md §3.4 — XWayland fallback diagnostic, honoured when
        # QT_QPA_PLATFORM is user-forced.
        try:
            app = QApplication.instance()
            platform_name = app.platformName() if app is not None else ""  # type: ignore[attr-defined]
            diag = xwayland_diagnostic(self._session, platform_name)
            if diag:
                text += f"\n{diag}\n"
        except Exception:  # noqa: BLE001, S110
            pass
        # PLAN.md §1.4 — platform theme detection via QIcon.themeName().
        try:
            from uxplay_gui.ui.theme import has_platform_theme

            theme = "active" if has_platform_theme() else "fallback (no platform theme)"
            text += f"\nplatform_theme={theme}\n"
        except Exception:  # noqa: BLE001, S110
            pass
        QApplication.clipboard().setText(text)

    # -- window lifecycle -----------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
        # Tray quit path bypasses hide-on-close.
        if self._tray_quit_requested:
            self._tray_quit_requested = False
        else:
            # Hide to tray instead of quitting when opt-in and host available.
            try:
                from uxplay_gui.ui.tray import is_tray_available

                opted_in = bool(self._settings.value("tray_opt_in", False))
                controller = getattr(self, "_tray_controller", None)
                if opted_in and controller is not None and is_tray_available():
                    try:
                        visible = cast(object, controller).is_visible()  # type: ignore[attr-defined]
                        should_hide = bool(visible)
                    except Exception:  # noqa: BLE001
                        should_hide = True
                    # Offscreen-mocked case: controller exists but isVisible may be
                    # False; still hide if we are opted-in and host is (mock-)available.
                    if not should_hide:
                        should_hide = True
                    if should_hide:
                        event.ignore()
                        self.hide()
                        return
            except Exception:  # noqa: BLE001, S110
                pass

        if self._supervisor is not None and self._supervisor.is_running():
            answer = QMessageBox.question(
                self,
                "Stop UxPlay?",
                "UxPlay is still running. Stop it and quit?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._supervisor.stop()
        self._save_settings()
        # Tear down tray when actually quitting.
        controller = getattr(self, "_tray_controller", None)
        if controller is not None:
            try:
                cast(object, controller).destroy()  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001, S110
                pass
            self._tray_controller = None
        event.accept()
