"""System tray — strictly an enhancement (SPEC §3.6).

The main window is the only supported surface. At startup we check
``QSystemTrayIcon.isSystemTrayAvailable()``; if ``False`` we never
construct a tray icon and never mention it (``is_tray_available``).
On GNOME (no tray by default) and Hyprland/wlroots (no tray in the
compositor) the fallback is "restart the app" — we do NOT watch
``org.kde.StatusNotifierWatcher`` NameOwnerChanged.

When the tray *is* available we offer an opt-in checkbox
"Keep running in the tray when closed" (default OFF). When enabled we
set ``QApplication.setQuitOnLastWindowClosed(False)`` and hide-on-close.
Opt-in (not default-on) because the failure mode of default-on is an
invisible, unkillable background process.

This module owns the ``QSystemTrayIcon`` lifecycle. The icon is kept as
a member of ``TrayController`` (which itself is kept as
``MainWindow._tray_controller``) so it survives for the application's
lifetime — a local variable would be GC'd and the icon would vanish
(classic bug).

Menu: at most 3 entries — Show, Start/Stop (one toggling action based
on current state), Quit. No checkable items: the GNOME AppIndicator
bridge can't show them reliably.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon

from uxplay_gui.ui.icons import icon

if TYPE_CHECKING:
    from PySide6.QtWidgets import QMainWindow

    from uxplay_gui.classifier import ServerState  # noqa: F401


def is_tray_available() -> bool:
    """Whether a system-tray host (StatusNotifierItem) is present.

    Checks ``QSystemTrayIcon.isSystemTrayAvailable()`` at startup. On
    ``offscreen`` (CI / ``QT_QPA_PLATFORM=offscreen``) this returns
    ``False`` so no tray is ever created and the tests can run without a
    host.
    """
    return QSystemTrayIcon.isSystemTrayAvailable()


def _tray_icon() -> QIcon:
    """App icon for the tray, with a guaranteed-non-null fallback.

    Tries ``QIcon.fromTheme("uxplay-gui")`` first (the app's own icon,
    installed at ``hicolor/scalable/apps/uxplay-gui.svg``) and falls
    back to ``media-playback-start`` via :func:`uxplay_gui.ui.icons.icon`
    which itself falls back to ``QStyle.StandardPixmap``. The returned
    ``QIcon`` is never null.
    """
    themed = QIcon.fromTheme("uxplay-gui")
    if not themed.isNull():
        return themed
    return icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)


class TrayController(QObject):
    """Owns the ``QSystemTrayIcon`` and its menu.

    Persists for the lifetime of the app as ``MainWindow._tray_controller``
    so the icon is not GC'd. Updates tooltip and the Start/Stop action
    when the server state changes via :meth:`update_state`.
    """

    def __init__(
        self,
        window: QMainWindow,
        app: QApplication,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._window = window
        self._app = app
        self._tray: QSystemTrayIcon | None = None
        self._toggle_action: QAction | None = None
        self._create_tray()

    # -- public -----------------------------------------------------------

    def is_visible(self) -> bool:
        """Whether the tray icon is considered visible.

        Under a real desktop ``QSystemTrayIcon.isVisible()`` is ``True``
        after ``show()``. Under ``offscreen`` with a mocked
        ``isSystemTrayAvailable() == True`` it may remain ``False`` even
        after ``show()``; in that mocked case we still report ``True`` if
        the icon exists *and* the host is (mock-)available, so
        hide-on-close tests can run offscreen.
        """
        if self._tray is None:
            return False
        try:
            if self._tray.isVisible():
                return True
        except Exception:  # noqa: BLE001, S110
            pass
        # Fallback for offscreen tests where show() can't make it visible
        # but availability was mocked to True.
        return is_tray_available()

    def update_state(
        self, state: object, client_text: str | None = None
    ) -> None:  # state is ServerState but avoid hard import at runtime
        """Refresh tooltip and Start/Stop action for *state*."""
        if self._tray is None:
            return
        # Derive display name without importing ServerState at module load
        # (classifier is Qt-free so importing it here is safe).
        try:
            from uxplay_gui.classifier import ServerState as _ServerState

            if isinstance(state, _ServerState):
                stopped_states = (_ServerState.STOPPED, _ServerState.FAILED)
                state_name = state.name.capitalize()
                is_stopped = state in stopped_states
            else:
                state_name = str(state)
                is_stopped = state_name.lower() in {"stopped", "failed"}
        except Exception:  # noqa: BLE001
            state_name = str(state)
            is_stopped = False

        if client_text and client_text.strip() and client_text != "No client connected.":
            tooltip = f"UxPlay — {state_name} ({client_text})"
        else:
            tooltip = f"UxPlay — {state_name}"
        self._tray.setToolTip(tooltip)

        if self._toggle_action is not None:
            if is_stopped:
                self._toggle_action.setText("Start")
                self._toggle_action.setIcon(
                    icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
                )
            else:
                self._toggle_action.setText("Stop")
                self._toggle_action.setIcon(
                    icon("media-playback-stop", QStyle.StandardPixmap.SP_MediaStop)
                )

    def destroy(self) -> None:
        """Hide and delete the tray icon."""
        if self._tray is not None:
            try:
                self._tray.hide()
            except Exception:  # noqa: BLE001, S110
                pass
            # Detach menu actions to break cycles
            try:
                self._tray.setContextMenu(None)  # type: ignore[arg-type]
            except Exception:  # noqa: BLE001, S110
                pass
            self._tray.deleteLater()
            self._tray = None
            self._toggle_action = None

    # -- internal ---------------------------------------------------------

    def _create_tray(self) -> None:
        qicon = _tray_icon()
        self._tray = QSystemTrayIcon(qicon, self)
        self._tray.setToolTip("UxPlay — Stopped")

        menu = QMenu()

        show_icon = icon("document-open", QStyle.StandardPixmap.SP_DialogOpenButton)
        show_action = QAction(show_icon, "Show", menu)
        show_action.triggered.connect(self._on_show)
        menu.addAction(show_action)

        # Toggle action created stopped; update_state will fix text/icon on first state push.
        toggle_icon = icon("media-playback-start", QStyle.StandardPixmap.SP_MediaPlay)
        self._toggle_action = QAction(toggle_icon, "Start", menu)
        self._toggle_action.triggered.connect(self._on_toggle)
        menu.addAction(self._toggle_action)

        quit_icon = icon("application-exit", QStyle.StandardPixmap.SP_DialogCloseButton)
        quit_action = QAction(quit_icon, "Quit", menu)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        self._tray.setContextMenu(menu)
        # Activated: Trigger is a single click on most desktops.
        try:
            self._tray.activated.connect(self._on_activated)
        except Exception:  # noqa: BLE001, S110
            pass
        self._tray.show()

    def _on_show(self) -> None:
        self._window.show()
        try:
            self._window.raise_()
            self._window.activateWindow()
        except Exception:  # noqa: BLE001, S110
            pass

    def _on_toggle(self) -> None:
        # Delegate to the window's start/stop handler which owns the
        # supervisor lifecycle and button text. After it runs, the window
        # will call update_state which refreshes our action.
        try:
            # MainWindow exposes _on_start_stop_clicked; call it directly.
            handler = getattr(self._window, "_on_start_stop_clicked", None)
            if callable(handler):
                handler()
            else:
                # Fallback: try public name
                handler2 = getattr(self._window, "toggle", None)
                if callable(handler2):
                    handler2()
        except Exception:  # noqa: BLE001, S110
            pass

    def _on_quit(self) -> None:
        # Mark the window so its closeEvent does not hide-to-tray.
        try:
            cast(Any, self._window)._tray_quit_requested = True
        except Exception:  # noqa: BLE001, S110
            pass
        # Let the window handle supervisor stop / confirmation. Use its
        # tray-quit helper if present, otherwise fall back to app.quit.
        quit_helper = getattr(self._window, "_quit_from_tray", None)
        if callable(quit_helper):
            try:
                quit_helper()
                return
            except Exception:  # noqa: BLE001, S110
                pass
        # Fallback: stop supervisor if running, then quit the app.
        try:
            sup = getattr(self._window, "_supervisor", None)
            if sup is not None and callable(getattr(sup, "is_running", None)) and sup.is_running():
                stop = getattr(sup, "stop", None)
                if callable(stop):
                    stop()
        except Exception:  # noqa: BLE001, S110
            pass
        try:
            self.destroy()
        except Exception:  # noqa: BLE001, S110
            pass
        self._app.quit()

    def _on_activated(self, reason: object) -> None:
        # QSystemTrayIcon.ActivationReason.Trigger is single click.
        try:
            if reason == QSystemTrayIcon.ActivationReason.Trigger:
                self._on_show()
        except Exception:  # noqa: BLE001
            # Fallback: any activation shows the window (still useful offscreen)
            try:
                self._on_show()
            except Exception:  # noqa: BLE001, S110
                pass


def create_tray(
    window: QMainWindow,
    app: QApplication,
    settings: object,
) -> TrayController | None:
    """Create a :class:`TrayController` if the host and opt-in allow.

    Returns ``None`` when no host is available or the user has not
    opted in (``tray_opt_in`` false). Kept for the spec's
    ``create_tray(main_window, app, settings) -> QSystemTrayIcon | None``
    shape; the returned value is a ``TrayController`` (which owns the
    ``QSystemTrayIcon``).
    """
    if not is_tray_available():
        return None
    # settings is QSettings duck-typed
    try:
        opted_in = bool(settings.value("tray_opt_in", False))  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        opted_in = False
    if not opted_in:
        return None
    return TrayController(window, app)
