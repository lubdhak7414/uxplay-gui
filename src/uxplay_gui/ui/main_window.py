"""The one window. Simple page + Advanced page (SPEC.md S:4), sharing one
OptionModel so no flag is ever owned by a page (PLAN.md S:1.7)."""

from __future__ import annotations

import json
import os
import signal
import socket

from PySide6.QtCore import QRegularExpression, QSettings, Qt
from PySide6.QtGui import QCloseEvent, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication,
    QFormLayout,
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
from uxplay_gui.onboarding import Blocker, check_all
from uxplay_gui.option_model import OptionModel
from uxplay_gui.option_widgets import (
    make_audio_combo,
    make_hostname_checkbox,
    make_name_field,
    make_pin_row,
    make_port_row,
    make_video_combo,
)
from uxplay_gui.rcfile import Option, render, write
from uxplay_gui.rcfile import read as read_rc
from uxplay_gui.supervisor import (
    Supervisor,
    find_stale_uxplay_pid,
    find_stdbuf_bin,
    find_uxplay_bin,
)
from uxplay_gui.ui.advanced_page import AdvancedPage
from uxplay_gui.ui.icons import icon
from uxplay_gui.ui.status_dot import StatusDot

DEFAULT_PORT = 35000


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("UxPlay")
        self.setMinimumSize(560, 520)

        self._settings = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        self._state = ServerState.STOPPED
        self._supervisor: Supervisor | None = None
        self._uxplay_bin = find_uxplay_bin()
        self._stdbuf_bin = find_stdbuf_bin()
        self._options = helpdoc.run_and_parse(self._uxplay_bin) if self._uxplay_bin else []
        self._effective_specs = self._options or advanced_options.SIMPLE_FALLBACK_SPECS

        self._model = OptionModel(self)
        self._load_model_from_settings()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        root.addWidget(self._build_onboarding_banner())
        root.addWidget(self._build_rc_import_banner())
        root.addLayout(self._build_top_row())
        root.addWidget(self._build_tabs(), stretch=1)
        root.addWidget(self._build_log_area(), stretch=1)

        self.statusBar().showMessage("Stopped")

        self._advanced_page.raw_box.set_text(str(self._settings.value("raw_options", "")))
        self._refresh_start_button_availability()
        self._refresh_onboarding_banner()
        self._check_stale_process()

    # -- construction -----------------------------------------------------

    def _build_onboarding_banner(self) -> QWidget:
        self.onboarding_box = QWidget()
        self.onboarding_layout = QVBoxLayout(self.onboarding_box)
        self.onboarding_layout.setContentsMargins(0, 0, 0, 8)
        self.onboarding_box.hide()
        return self.onboarding_box

    def _refresh_onboarding_banner(self) -> None:
        """Detection only, per the project's onboarding policy: this app
        never runs sudo, toggles a firewall, or starts/stops avahi itself —
        it only ever surfaces a copy-pasteable command for the user to run.
        """
        while self.onboarding_layout.count():
            item = self.onboarding_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        blockers = check_all()
        if not blockers:
            self.onboarding_box.hide()
            return

        for blocker in blockers:
            self.onboarding_layout.addWidget(self._build_blocker_row(blocker))

        dismiss_row = QHBoxLayout()
        dismiss_button = QPushButton("Dismiss")
        dismiss_button.clicked.connect(self.onboarding_box.hide)
        dismiss_row.addStretch(1)
        dismiss_row.addWidget(dismiss_button)
        self.onboarding_layout.addLayout(dismiss_row)

        self.onboarding_box.show()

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
        layout = QHBoxLayout(self.rc_import_box)
        layout.setContentsMargins(4, 4, 4, 4)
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
        tabs.addTab(self._build_simple_page(), "Simple")
        self._advanced_page = AdvancedPage(self._options, self._model)
        tabs.addTab(self._advanced_page, "Advanced")
        return tabs

    def _build_simple_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self._build_form())
        layout.addWidget(self._build_status_area())
        layout.addStretch(1)
        return page

    def _build_top_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.start_stop_button = QPushButton("Start")
        self.start_stop_button.setMinimumHeight(48)
        font = self.start_stop_button.font()
        font.setPointSize(font.pointSize() + 2)
        self.start_stop_button.setFont(font)
        self.start_stop_button.clicked.connect(self._on_start_stop_clicked)

        self.status_dot = StatusDot()
        self.state_label = QLabel("Stopped")

        row.addWidget(self.start_stop_button)
        row.addSpacing(12)
        row.addWidget(self.status_dot)
        row.addWidget(self.state_label)
        row.addStretch(1)
        return row

    def _build_form(self) -> QFormLayout:
        form = QFormLayout()

        self.name_edit = make_name_field(self._model, socket.gethostname())
        form.addRow("Name shown on your iPhone", self.name_edit)

        self.hostname_check = make_hostname_checkbox(self._model)
        form.addRow("", self.hostname_check)

        pin_row = QHBoxLayout()
        self.pin_check, self.pin_edit = make_pin_row(self._model)
        self.pin_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]{4}")))
        pin_row.addWidget(self.pin_check)
        pin_row.addWidget(self.pin_edit)
        form.addRow("PIN", pin_row)

        self.video_combo = make_video_combo(self._model)
        form.addRow("Video output", self.video_combo)

        self.audio_combo = make_audio_combo(self._model)
        form.addRow("Audio output", self.audio_combo)

        port_row = QHBoxLayout()
        self.port_check, self.port_spin = make_port_row(self._model, DEFAULT_PORT)
        port_row.addWidget(self.port_check)
        port_row.addWidget(self.port_spin)
        form.addRow("Network port", port_row)

        return form

    def _build_status_area(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)

        self.client_label = QLabel("No client connected.")
        layout.addWidget(self.client_label)

        self.pin_display = QLabel("")
        pin_font = self.pin_display.font()
        pin_font.setPointSize(pin_font.pointSize() + 20)
        pin_font.setBold(True)
        self.pin_display.setFont(pin_font)
        self.pin_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pin_display.hide()
        layout.addWidget(self.pin_display)

        return box

    def _build_log_area(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)

        self.log_pane = QPlainTextEdit()
        self.log_pane.setReadOnly(True)
        self.log_pane.setMaximumBlockCount(2000)
        self.log_pane.setFont(self._monospace_font())
        layout.addWidget(self.log_pane, stretch=1)

        buttons_row = QHBoxLayout()
        copy_button = QPushButton("Copy log")
        copy_button.setIcon(icon("edit-copy", QStyle.StandardPixmap.SP_DialogSaveButton))
        copy_button.clicked.connect(self._on_copy_log_clicked)
        diagnostics_button = QPushButton("Copy diagnostics")
        diagnostics_button.clicked.connect(self._on_copy_diagnostics_clicked)
        buttons_row.addWidget(copy_button)
        buttons_row.addWidget(diagnostics_button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)

        return box

    def _monospace_font(self) -> QFont:
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        return font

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
        self._supervisor.start(str(paths.RC_PATH))
        self.start_stop_button.setText("Stop")

    def _stop(self) -> None:
        if self._supervisor is not None:
            self._supervisor.stop()

    def _on_process_finished(self) -> None:
        self._set_state(ServerState.STOPPED)
        self.start_stop_button.setText("Start")
        self.pin_display.hide()
        self.client_label.setText("No client connected.")

    def _on_start_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Could not start UxPlay", message)
        self._on_process_finished()

    def _on_line(self, line: str) -> None:
        self.log_pane.appendPlainText(line)
        event = classify(line)
        self._state = fold(self._state, event)
        self._apply_state()
        if event.kind is EventKind.PIN_ANNOUNCED and event.pin:
            self.pin_display.setText(event.pin)
            self.pin_display.show()
        elif event.kind is EventKind.CLIENT_CONNECTED and event.client:
            self.client_label.setText(f"Connected: {event.client}")
        elif event.kind is EventKind.CLIENT_DISCONNECTED:
            self.client_label.setText("No client connected.")
            self.pin_display.hide()
        elif event.kind is EventKind.UNKNOWN_OPTION:
            QMessageBox.critical(
                self,
                "UxPlay refused to start",
                f"Unknown option: {event.flag}\n\n"
                f"This usually means a stale or unsupported flag ended up "
                f"in the config file. Delete it and try again.",
            )

    def _set_state(self, state: ServerState) -> None:
        self._state = state
        self._apply_state()

    def _apply_state(self) -> None:
        self.status_dot.set_state(self._state)
        self.state_label.setText(self._state.name.capitalize())
        self.statusBar().showMessage(self._state.name.capitalize())
        self.setWindowTitle(
            "UxPlay" if self._state == ServerState.STOPPED else f"UxPlay — {self._state.name.lower()}"
        )

    # -- log / diagnostics --------------------------------------------------

    def _on_copy_log_clicked(self) -> None:
        QApplication.clipboard().setText(self.log_pane.toPlainText())

    def _on_copy_diagnostics_clicked(self) -> None:
        env = collect_environment()
        options, raw_lines = self._build_rc_options()
        rc_text = render(options, raw_lines)
        text = format_diagnostics(env, redact_rc_text(rc_text))
        QApplication.clipboard().setText(text)

    # -- window lifecycle -----------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:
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
        event.accept()
