"""Entry point: QApplication setup and the platform-theme decisions.

PLAN.md S:1.4 — detect an active platform theme *after* constructing
QApplication (never from QT_QPA_PLATFORMTHEME, which is unset on a default
KDE Plasma session yet Breeze still resolves). No `setStyle("Fusion")`
call: it was measured to be a no-op on Plasma and fusion is already the
default elsewhere.
"""

from __future__ import annotations

import sys

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

from uxplay_gui.singleinstance import SingleInstanceGuard
from uxplay_gui.ui.icons import init_icon_fallback
from uxplay_gui.ui.main_window import MainWindow
from uxplay_gui.ui.qss import apply_qss


def main() -> int:
    if "--diagnostics" in sys.argv:
        return _print_diagnostics()

    # SPEC.md §3.8 — Wayland compositors associate the window with the
    # .desktop entry via this name. Call before window creation (and via
    # QGuiApplication for the static Wayland path).
    QGuiApplication.setDesktopFileName("uxplay-gui")
    app = QApplication(sys.argv)
    app.setApplicationName("UxPlay")
    app.setDesktopFileName("uxplay-gui")
    app.setQuitOnLastWindowClosed(True)

    init_icon_fallback()
    apply_qss(app)

    guard = SingleInstanceGuard()
    if not guard.try_acquire():
        guard.ping_existing()
        return 0

    window = MainWindow()

    def _raise_window() -> None:
        window.show()
        window.raise_()
        window.activateWindow()

    guard.raiseRequested.connect(_raise_window)

    window.show()
    return app.exec()


def _print_diagnostics() -> int:
    from uxplay_gui import paths
    from uxplay_gui.diagnostics import collect_environment, format_diagnostics, redact_rc_text
    from uxplay_gui.supervisor import find_stdbuf_bin, find_uxplay_bin

    env = collect_environment()
    env["uxplay_bin"] = find_uxplay_bin() or "<not found>"
    env["stdbuf_bin"] = find_stdbuf_bin() or "<not found>"
    try:
        rc_text = redact_rc_text(paths.RC_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        rc_text = "(no readable rc file: it is written when you press Start)"
    print(format_diagnostics(env, rc_text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
