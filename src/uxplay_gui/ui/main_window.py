"""Simplified window — one card, one action. No tabs, no Advanced, no clutter."""

from __future__ import annotations

import socket

from PySide6.QtCore import QRegularExpression, QSettings, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from uxplay_gui import paths
from uxplay_gui.classifier import EventKind, ServerState, classify, fold
from uxplay_gui.diagnostics import collect_environment, format_diagnostics, redact_rc_text
from uxplay_gui.option_model import OptionModel
from uxplay_gui.rcfile import Option, UnrepresentableValue, render, write
from uxplay_gui.supervisor import (
    Supervisor,
    find_stale_uxplay_pid,
    find_stdbuf_bin,
    find_uxplay_bin,
    terminate_and_wait,
)
from uxplay_gui.ui.animations import fade_in, pulse_status_dot
from uxplay_gui.ui.icons import icon
from uxplay_gui.ui.status_dot import StatusDot

# Generous: GStreamer can take a while to build its cache on the first start.
START_TIMEOUT_MS = 60_000


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("UxPlay")
        self.setMinimumSize(520, 640)
        self.resize(560, 700)

        self._settings = QSettings(paths.SETTINGS_ORG, paths.SETTINGS_APP)
        self._state = ServerState.STOPPED
        self._supervisor: Supervisor | None = None
        self._uxplay_bin = find_uxplay_bin()
        self._stdbuf_bin = find_stdbuf_bin()
        self._model = OptionModel(self)
        self._client_connected = False
        self._running_port: tuple[str, str] | None = None
        self._reached_running = False
        self._failure: str | None = None
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.timeout.connect(self._on_start_timeout)
        self._pulse_anim = None
        self._log_collapsed = bool(self._settings.value("log_collapsed", True, type=bool))

        # Load minimal model (n, pin, p)
        self._load_model()

        # -- build UI -- scrollable to prevent card collapse on small height
        from PySide6.QtWidgets import QScrollArea

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setCentralWidget(scroll)

        central = QWidget()
        scroll.setWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(18)

        # Header
        root.addLayout(self._build_header())

        # Main card — prevent collapse, tall enough for 54px inputs
        main_card = self._build_main_card()
        main_card.setMinimumHeight(340)
        root.addWidget(main_card)

        # Status card
        status_card = self._build_status_card()
        status_card.setMinimumHeight(56)
        root.addWidget(status_card)

        # Log toggle + log
        root.addLayout(self._build_log_toggle())
        log_w = self._build_log()
        root.addWidget(log_w)

        root.addStretch(1)

        # Footer actions
        root.addLayout(self._build_footer())

        self.statusBar().showMessage("Ready — press Start")
        self._build_menu()
        self._refresh_port_label()
        self._refresh_start_availability()
        self._setup_theme()
        # auto-show wizard on first run
        try:
            if not bool(self._settings.value("wizard_done", False)):
                QTimer.singleShot(600, self._open_wizard)
        except Exception:
            pass

    # -- header --
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)

        # App title block
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("UxPlay")
        title.setObjectName("appTitle")
        subtitle = QLabel("AirPlay receiver  ·  one click to start")
        subtitle.setObjectName("appSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)

        # Status
        status_col = QHBoxLayout()
        status_col.setSpacing(8)
        self.status_dot = StatusDot()
        self.state_label = QLabel("Stopped")
        self.state_label.setObjectName("statePill")
        status_col.addWidget(self.status_dot)
        status_col.addWidget(self.state_label)
        status_col.addStretch(1)
        title_col.addLayout(status_col)

        row.addLayout(title_col, stretch=1)

        self.start_btn = QPushButton("Start")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.setProperty("running", False)
        self.start_btn.setMinimumHeight(44)
        self.start_btn.setMinimumWidth(132)
        self.start_btn.setIcon(icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay))
        self.start_btn.clicked.connect(self._on_start_stop)
        row.addWidget(self.start_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        return row

    # -- main card --
    def _build_main_card(self) -> QWidget:
        card = QWidget()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        # Device name
        name_title = QLabel("Device name")
        name_title.setObjectName("fieldLabel")
        lay.addWidget(name_title)

        self.name_edit = self._make_name_field()
        lay.addWidget(self.name_edit)

        hint = QLabel("Shown on iPhone / iPad in AirPlay list")
        hint.setObjectName("hintLabel")
        lay.addWidget(hint)

        # divider
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        line.setObjectName("divider")
        lay.addWidget(line)

        # PIN
        pin_header = QLabel("Security")
        pin_header.setObjectName("fieldLabel")
        lay.addWidget(pin_header)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(10)
        self.pin_check = QCheckBox("Require PIN")
        self.pin_check.setToolTip("If off, any device on the network can connect")
        # bind to model presence key pin?
        self.pin_check.setChecked(bool(self._model.get("pin?") == "1"))
        self.pin_check.toggled.connect(self._on_pin_toggled)
        pin_row.addWidget(self.pin_check)
        pin_row.addStretch(1)
        lay.addLayout(pin_row)

        self.pin_edit = self._make_pin_field()
        self.pin_edit.setVisible(self.pin_check.isChecked())
        self.pin_edit.setEnabled(self.pin_check.isChecked())
        self.pin_edit.setPlaceholderText("4 digits")
        self.pin_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9]{0,4}")))
        self.pin_edit.textChanged.connect(self._on_pin_text_changed)
        lay.addWidget(self.pin_edit)

        pin_hint = QLabel("Optional — leave off for quick testing on trusted Wi-Fi")
        pin_hint.setObjectName("hintLabel")
        pin_hint.setVisible(self.pin_check.isChecked())
        lay.addWidget(pin_hint)
        # keep refs for toggle
        self._pin_hint = pin_hint

        return card

    def _make_name_field(self):
        from PySide6.QtWidgets import QLineEdit

        edit = QLineEdit()
        edit.setPlaceholderText(socket.gethostname())
        edit.setText(self._model.get("n", ""))
        edit.setClearButtonEnabled(True)
        edit.textChanged.connect(lambda t: self._model.set("n", t))
        self._model.changed.connect(
            lambda f: edit.setText(self._model.get("n")) if f == "n" else None
        )
        return edit

    def _make_pin_field(self):
        from PySide6.QtWidgets import QLineEdit

        edit = QLineEdit()
        edit.setEchoMode(QLineEdit.EchoMode.Password)
        edit.setText(self._model.get("pin", ""))
        edit.setMaxLength(4)
        return edit

    def _on_pin_toggled(self, checked: bool) -> None:
        self.pin_edit.setVisible(checked)
        self._pin_hint.setVisible(checked)
        self.pin_edit.setEnabled(checked)
        self._model.set("pin?", "1" if checked else "")
        self._save_settings()
        if checked:
            self.pin_edit.setFocus()

    def _on_pin_text_changed(self, text: str) -> None:
        # keep only digits
        digits = "".join(c for c in text if c.isdigit())[:4]
        if digits != text:
            self.pin_edit.blockSignals(True)
            self.pin_edit.setText(digits)
            self.pin_edit.blockSignals(False)
        self._model.set("pin", digits)
        self._save_settings()

    # -- status card --
    def _build_status_card(self) -> QWidget:
        card = QWidget()
        card.setObjectName("cardSecondary")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        self.client_label = QLabel("Not running — press Start")
        self.client_label.setObjectName("statusText")
        try:
            fade_in(self.client_label, 150)
        except Exception:
            pass
        lay.addWidget(self.client_label)

        self.detail_label = QLabel("")
        self.detail_label.setObjectName("hintLabel")
        self.detail_label.hide()
        lay.addWidget(self.detail_label)

        return card

    # -- log --
    def _build_log_toggle(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.log_toggle_btn = QPushButton("Show log  ▾" if self._log_collapsed else "Hide log  ▴")
        self.log_toggle_btn.setObjectName("ghostButton")
        self.log_toggle_btn.clicked.connect(self._toggle_log)
        row.addWidget(self.log_toggle_btn)
        row.addStretch(1)

        self.clear_log_btn = QPushButton("Clear")
        self.clear_log_btn.setObjectName("ghostButton")
        self.clear_log_btn.clicked.connect(lambda: self.log_edit.clear())
        row.addWidget(self.clear_log_btn)
        return row

    def _build_log(self) -> QWidget:
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setMaximumBlockCount(2000)
        self.log_edit.setPlaceholderText("Server output will appear here…")
        # taller so one line is not lost — shows ~10 lines, expands with content
        self.log_edit.setMinimumHeight(200)
        self.log_edit.setMaximumHeight(320)
        self.log_edit.setObjectName("logEdit")
        self.log_edit.setProperty("monospace", True)
        self.log_edit.setVisible(not self._log_collapsed)
        return self.log_edit

    def _toggle_log(self) -> None:
        self._log_collapsed = not self._log_collapsed
        self.log_edit.setVisible(not self._log_collapsed)
        self.log_toggle_btn.setText("Show log  ▾" if self._log_collapsed else "Hide log  ▴")
        self._settings.setValue("log_collapsed", self._log_collapsed)

    # -- footer --
    def _build_footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)

        help_btn = QPushButton("How to connect")
        help_btn.setObjectName("ghostButton")
        help_btn.clicked.connect(self._show_help)
        row.addWidget(help_btn)

        port_btn = QPushButton("Change port")
        port_btn.setObjectName("ghostButton")
        port_btn.setToolTip("Auto or fixed port for firewall")
        port_btn.clicked.connect(self._open_port_dialog)
        row.addWidget(port_btn)

        row.addStretch(1)

        diag_btn = QPushButton("Diagnostics")
        diag_btn.setObjectName("ghostButton")
        diag_btn.clicked.connect(self._show_diagnostics)
        row.addWidget(diag_btn)

        return row

    def _open_wizard(self) -> None:
        try:
            from uxplay_gui.ui.simple_wizard import SimpleSetupWizard

            wiz = SimpleSetupWizard(self._model, self)
            # apply QSS to wizard as well
            from uxplay_gui.ui.qss import apply_qss

            apply_qss(wiz)
            wiz.exec()
            self._settings.setValue("wizard_done", True)
            self._save_settings()
            self._refresh_port_label()
        except Exception:
            pass

    def _open_port_dialog(self) -> None:
        # "Change port" means change port — a direct dialog, not the whole
        # setup wizard with its unrelated intro checklist.
        try:
            from uxplay_gui.ui.qss import apply_qss
            from uxplay_gui.ui.simple_wizard import PortDialog

            dlg = PortDialog(self._model, self)
            apply_qss(dlg)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                self._save_settings()
                self._refresh_port_label()
        except Exception:
            pass

    def _port_setting(self) -> tuple[str, str]:
        fixed = self._model.get("p?") == "1"
        return ("1", self._model.get("p") or "35000") if fixed else ("", "")

    def _refresh_port_label(self) -> None:
        # show the chosen port in the status card
        fixed, base = self._port_setting()
        running = self._state in (ServerState.STARTING, ServerState.RUNNING)
        pending = running and self._port_setting() != self._running_port
        suffix = " — applies after restart" if pending else ""
        if fixed:
            last = int(base) + 2
            self.detail_label.setText(f"Port: Fixed {base} · {base}:{last}{suffix}")
        elif pending:
            self.detail_label.setText(f"Port: Automatic{suffix}")
        else:
            if not self._client_connected:
                self.detail_label.hide()
            return
        self.detail_label.show()

    def _show_help(self) -> None:
        name = (self._model.get("n") or socket.gethostname()).strip() or socket.gethostname()
        pin = self._model.get("pin") if self._model.get("pin?") == "1" else ""
        pin_line = f"\nPIN: {pin}" if pin else ""
        if self._model.get("p?") == "1":
            base = int(self._model.get("p") or "35000")
            firewall = f"check the firewall allows {base}-{base + 2}/tcp+udp and 5353/udp."
        else:
            firewall = (
                "and a firewall is on, choose a fixed port with Change port, "
                "then allow it and 5353/udp."
            )
        QMessageBox.information(
            self,
            "How to connect",
            f"1. Connect iPhone/iPad to the same Wi-Fi as this computer.\n"
            f"2. Open Control Center → Screen Mirroring.\n"
            f"3. Choose “{name}”.{pin_line}\n\n"
            f"If it doesn’t appear, {firewall}",
        )

    def _show_diagnostics(self) -> None:
        env = collect_environment()
        env["uxplay_bin"] = self._uxplay_bin or "<not found>"
        env["stdbuf_bin"] = self._stdbuf_bin or "<not found>"
        # build redacted rc preview
        try:
            opts = self._build_options()
            rc_text = render(opts, [])
            env_rc = redact_rc_text(rc_text)
        except Exception:
            env_rc = "(unavailable)"
        text = format_diagnostics(env, env_rc)
        box = QMessageBox(self)
        box.setWindowTitle("Diagnostics")
        box.setText("Copy this for bug reports — secrets are redacted.")
        box.setDetailedText(text)
        box.exec()

    # -- menu --
    def _build_menu(self) -> None:
        m = self.menuBar()
        file_m = m.addMenu("&File")
        quit_a = file_m.addAction("Quit")
        quit_a.setShortcut("Ctrl+Q")
        quit_a.triggered.connect(self.close)

        help_m = m.addMenu("&Help")
        wiz_a = help_m.addAction("Setup wizard…")
        wiz_a.triggered.connect(lambda: self._open_wizard())
        diag_a = help_m.addAction("Diagnostics…")
        diag_a.triggered.connect(self._show_diagnostics)
        about_a = help_m.addAction("About UxPlay GUI")
        about_a.triggered.connect(
            lambda: QMessageBox.about(
                self,
                "About",
                "UxPlay GUI — minimal, modern, cross-platform.\nPySide6, no Electron.",
            )
        )

    # -- model I/O --
    def _load_model(self) -> None:
        self._model.set("n", str(self._settings.value("n", "")))
        # Older versions accepted up to 8 digits, which uxplay cannot use.
        pin = str(self._settings.value("pin", ""))
        self._model.set("pin", pin if len(pin) <= 4 else "")
        self._model.set("pin?", str(self._settings.value("pin?", "")))
        # Older versions allowed 65534/65535, which uxplay rejects (it needs n+2).
        port = str(self._settings.value("p", ""))
        self._model.set("p", "65533" if port in ("65534", "65535") else port)
        self._model.set("p?", str(self._settings.value("p?", "")))

    def _save_settings(self) -> None:
        self._settings.setValue("n", self._model.get("n"))
        self._settings.setValue("pin", self._model.get("pin"))
        self._settings.setValue("pin?", self._model.get("pin?"))
        self._settings.setValue("p", self._model.get("p"))
        self._settings.setValue("p?", self._model.get("p?"))

    def _build_options(self) -> list[Option]:
        opts: list[Option] = []
        # -nh: otherwise uxplay appends "@hostname" to the name this window shows.
        opts.append(Option(flag="nh", value="", required=False))
        n = self._model.get("n").strip() or socket.gethostname()
        opts.append(Option(flag="n", value=n, required=True))
        if self._model.get("pin?") == "1":
            pin = self._model.get("pin").strip()
            if pin:
                opts.append(Option(flag="pin", value=pin, required=True))
        if self._model.get("p?") == "1":
            p = self._model.get("p").strip()
            if p:
                opts.append(Option(flag="p", value=p, required=True))
        return opts

    def _refresh_start_availability(self) -> None:
        ok = bool(self._uxplay_bin and self._stdbuf_bin)
        self.start_btn.setEnabled(ok)
        if not ok:
            self.start_btn.setToolTip("uxplay or stdbuf not found — install uxplay and coreutils")
            self.state_label.setText("Missing dependency")
            # Start looks pressable but does nothing — say why where the eye
            # actually lands, not only in a tooltip nobody hovers.
            self.client_label.setText(
                "Can't start — uxplay or stdbuf not found. Install them and reopen."
            )
            self.detail_label.hide()
            self.statusBar().showMessage("Missing dependency — see message above")
        else:
            self.start_btn.setToolTip("")

    def _setup_theme(self) -> None:
        try:
            from PySide6.QtGui import QGuiApplication

            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(lambda _: self._apply_state_style())
        except Exception:
            pass

    def _apply_state_style(self) -> None:
        # refresh pill/state after theme change
        self._set_state(self._state)

    # -- supervisor --
    def _on_start_stop(self) -> None:
        if self._state in (ServerState.RUNNING, ServerState.STARTING):
            self._stop()
        else:
            self._start()

    def _terminate_stale_process(self) -> None:
        # A GUI killed without a chance to clean up (no PR_SET_PDEATHSIG in
        # PySide6) leaves `uxplay` running and holding its ports — the most
        # common cause of a fresh start silently failing to bind.
        try:
            pid = find_stale_uxplay_pid()
            if pid is not None:
                terminate_and_wait(pid)
                self.log_edit.appendPlainText(
                    f"(stopped a leftover uxplay process from a previous session, pid {pid})\n"
                )
        except Exception:
            pass

    def _start(self) -> None:
        if not self._uxplay_bin or not self._stdbuf_bin:
            QMessageBox.warning(self, "Missing", "uxplay or stdbuf not found.")
            return
        # validate PIN if required
        if self._model.get("pin?") == "1":
            pin = self._model.get("pin").strip()
            # uxplay rejects anything but 4 digits, and also rejects 0000
            if len(pin) != 4 or not pin.isdigit() or pin == "0000":
                QMessageBox.warning(
                    self, "PIN", "PIN must be 4 digits (not 0000), or turn off Require PIN."
                )
                self.pin_edit.setFocus()
                return
        if self._model.get("n").strip().startswith("-"):
            QMessageBox.warning(self, "Device name", "The device name cannot start with “-”.")
            return
        self._save_settings()
        opts = self._build_options()
        rc_path = str(paths.RC_PATH)
        try:
            paths.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            write(rc_path, opts, [])
        except UnrepresentableValue:
            QMessageBox.warning(
                self,
                "Device name",
                "UxPlay cannot use this device name. Remove tabs or unusual spaces, do not use "
                "both ' and \", and do not end it with a backslash.",
            )
            return
        except Exception as e:
            QMessageBox.warning(self, "Config", f"Could not write rc file: {e}")
            return

        self._failure = None
        self._reached_running = False
        self._running_port = self._port_setting()
        self._set_state(ServerState.STARTING)
        self.log_edit.clear()
        self._terminate_stale_process()
        self.log_edit.appendPlainText(f"$ uxplay -rc {rc_path}\n")

        self._supervisor = Supervisor(self._uxplay_bin, self._stdbuf_bin, self)
        self._supervisor.lineReceived.connect(self._on_output)
        self._supervisor.finished.connect(self._on_process_finished)
        self._supervisor.startFailed.connect(self._on_start_failed)
        self._supervisor.start(rc_path)
        self._start_timer.start(START_TIMEOUT_MS)

    def _stop(self) -> None:
        self._set_state(ServerState.STOPPING)
        if self._supervisor is not None:
            try:
                self._supervisor.stop()
            except Exception:
                pass

    def _on_output(self, text: str) -> None:
        # keep log hidden unless user clicks Show log — never auto-show
        self.log_edit.appendPlainText(text.rstrip())
        # classifier
        try:
            if self._state == ServerState.FAILED:
                return
            event = classify(text)
            if event.kind == EventKind.SOCKET_ERROR and self._state == ServerState.STARTING:
                self._fail("Couldn't start — the network port is already in use. See log below.")
                return
            new_state = fold(self._state, event)
            # Only _stop() may enter STOPPING: uxplay also prints "Stopping..."
            # when it gives up on its own, which must end up as FAILED. Lines
            # drained while we are stopping it must not revive the state either.
            if (
                new_state not in (self._state, ServerState.STOPPING)
                and self._state != ServerState.STOPPING
            ):
                self._set_state(new_state)
            # client label — driven by the structured event, not substring
            # matching on raw text (uxplay's own startup banner contains the
            # word "AirPlay", which used to false-trigger "connected").
            if event.kind in (EventKind.CLIENT_CONNECTING, EventKind.REGISTERED_CLIENT):
                self._client_connected = True
                self.client_label.setText("Client connected — streaming…")
                detail = event.client or event.client_name or event.device_id
                if detail:
                    self.detail_label.setText(str(detail)[:180])
                    self.detail_label.show()
            elif (
                event.kind in (EventKind.CONNECTION_CLOSED, EventKind.LOST_CONNECTION)
                and self._state == ServerState.RUNNING
            ):
                self._client_connected = False
                self.client_label.setText("Waiting for a device to connect…")
                self.detail_label.hide()
                self._refresh_port_label()
        except Exception:
            pass

    def _on_process_finished(self) -> None:
        # Supervisor.finished carries no exit code (SPEC S:2.5) — a clean
        # stop is one *we* requested; anything else exiting on its own is a
        # crash, even at exit code 0 (e.g. killed by a signal).
        was_requested = self._state == ServerState.STOPPING
        self._supervisor = None
        if self._state == ServerState.FAILED:
            return  # already explained by _fail() or an earlier line
        if was_requested:
            self._set_state(ServerState.STOPPED)
            self.statusBar().showMessage("Stopped", 3000)
        else:
            if self._reached_running:
                self._failure = "UxPlay stopped unexpectedly — see log below"
            self._set_state(ServerState.FAILED)
            self.statusBar().showMessage("uxplay exited unexpectedly — see log", 5000)

    def _on_start_failed(self, message: str) -> None:
        self._supervisor = None
        self._set_state(ServerState.FAILED)
        self.log_edit.appendPlainText(message)
        self.statusBar().showMessage("Could not launch uxplay — see log", 5000)

    def _fail(self, message: str) -> None:
        """Give up on a uxplay that is still running, and say why."""
        self._failure = message
        self._set_state(ServerState.FAILED)
        if self._supervisor is not None:
            # Later, not now: this can be called while its output is being read.
            QTimer.singleShot(0, self._supervisor.stop)

    def _on_start_timeout(self) -> None:
        if self._state == ServerState.STARTING:
            self._fail("Couldn't start — UxPlay was not ready within a minute. See log below.")

    def _expand_log(self) -> None:
        if self._log_collapsed:
            self._toggle_log()

    def _set_state(self, state: ServerState) -> None:
        self._state = state
        if state != ServerState.STARTING:
            self._start_timer.stop()
        if state == ServerState.RUNNING:
            self._reached_running = True
        is_running = state in (ServerState.RUNNING, ServerState.STARTING)
        self.status_dot.set_state(state)
        labels = {
            ServerState.STOPPED: "Stopped",
            ServerState.STARTING: "Starting…",
            ServerState.RUNNING: "Running",
            ServerState.STOPPING: "Stopping…",
            ServerState.FAILED: "Failed",
        }
        self.state_label.setText(labels.get(state, state.name))

        if state == ServerState.STOPPED:
            self._client_connected = False
            self.client_label.setText("Not running — press Start")
            self.detail_label.hide()
        elif state == ServerState.STARTING:
            self.client_label.setText("Starting…")
            self.detail_label.hide()
        elif state == ServerState.RUNNING and not self._client_connected:
            self.client_label.setText("Waiting for a device to connect…")
        elif state == ServerState.STOPPING:
            self.client_label.setText("Stopping…")
        elif state == ServerState.FAILED:
            self._client_connected = False
            self.client_label.setText(self._failure or "Couldn't start — see log below")
            self.detail_label.hide()
            self._expand_log()

        idle = (ServerState.STOPPED, ServerState.STARTING, ServerState.RUNNING)
        if state in idle and not self._client_connected:
            self._refresh_port_label()

        self.start_btn.setText("Stop" if is_running else "Start")
        self.start_btn.setProperty("running", is_running)
        self.start_btn.style().unpolish(self.start_btn)
        self.start_btn.style().polish(self.start_btn)
        self.start_btn.setIcon(
            icon(
                "media-playback-stop" if is_running else "media-playback-start",
                QStyle.StandardPixmap.SP_MediaStop
                if is_running
                else QStyle.StandardPixmap.SP_MediaPlay,
            )
        )
        # pulse when running
        try:
            if state == ServerState.RUNNING:
                if self._pulse_anim is None:
                    self._pulse_anim = pulse_status_dot(self.status_dot, 900)
            else:
                if self._pulse_anim is not None:
                    try:
                        self._pulse_anim.stop()
                    except Exception:
                        pass
                    self._pulse_anim = None
        except Exception:
            pass
        # keep fields readable when running — readOnly not disabled
        self.name_edit.setReadOnly(is_running)
        # keep visual enabled but prevent toggle when running
        self.pin_check.setEnabled(not is_running)
        # pin field: hidden when not required, readOnly when running
        is_pin_required = self.pin_check.isChecked()
        self.pin_edit.setVisible(is_pin_required)
        if hasattr(self, "_pin_hint"):
            self._pin_hint.setVisible(is_pin_required)
        if is_running:
            self.pin_edit.setReadOnly(True)
            self.pin_edit.setEnabled(is_pin_required)
        else:
            self.pin_edit.setReadOnly(False)
            self.pin_edit.setEnabled(is_pin_required)

        bar_msgs = {
            ServerState.STOPPED: "Ready — press Start",
            ServerState.STARTING: "Starting UxPlay…",
            ServerState.RUNNING: "Running — open Screen Mirroring on iPhone",
            ServerState.STOPPING: "Stopping…",
            ServerState.FAILED: "Failed — check log and diagnostics",
        }
        self.statusBar().showMessage(bar_msgs.get(state, state.name))

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._state in (ServerState.RUNNING, ServerState.STARTING):
            btn = QMessageBox.question(
                self,
                "Quit",
                "UxPlay is running. Stop and quit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if btn != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._stop()
        self._save_settings()
        event.accept()
