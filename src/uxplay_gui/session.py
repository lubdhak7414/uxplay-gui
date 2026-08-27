"""Session detection (SPEC.md §3.1, PLAN §1.4).

No Qt import, ever. This module is pure-env reading so it is testable
without an event loop or a display, matching the Qt-free invariant for
helpdoc/rcfile/probe/classifier and friends.

Detection dataclass (frozen, read once at startup)
---------------------------------------------------
- ``XDG_SESSION_TYPE`` — normalized to ``"wayland" | "x11" | "tty"``;
  any other value (including missing) falls through to ``"generic"``
  which is a first-class path rather than an afterthought (every desktop
  not explicitly tested gets it, per SPEC.md §3.1 generic branch).
- ``XDG_CURRENT_DESKTOP`` — colon-separated, uppercased, membership-tested.
  Handles ``"ubuntu:GNOME"`` (Ubuntu), ``"HYPRLAND"``, ``"KDE"``, etc.
  by splitting on ``":"`` and uppercasing each segment before testing.
  ``is_hyprland()`` checks ``"HYPRLAND" in desktops``.
- ``QT_QPA_PLATFORM`` — whether the user has already forced a Qt platform
  (e.g. ``"xcb"`` to work around Wayland bugs). Honoured verbatim;
  Xwayland-fallback diagnostics are suppressed when it is set (SPEC.md
  §3.4: honour, do not fight, a user's ``QT_QPA_PLATFORM=xcb``).
- ``WAYLAND_DISPLAY`` / ``DISPLAY`` — ``has_display`` is true iff either
  is non-empty; ``"tty"`` with no display is headless (offers ``-vs 0``
  prominently, defaults to ``autovideosink`` per SPEC.md §3.7).

Must NOT use ``QT_QPA_PLATFORMTHEME`` to detect whether a platform theme
is active — on a default KDE Plasma session that variable is *unset* yet
Qt still resolves Breeze via ``XDG_CURRENT_DESKTOP``. Detect a theme only
after constructing ``QApplication``, by testing ``QIcon.themeName() != ""``
(or ``style().objectName() != "fusion"``) — see :mod:`uxplay_gui.ui.theme`
``has_platform_theme()`` / ``detect_platform_theme_after_app()`` (PLAN
§1.4). This module therefore never reads ``QT_QPA_PLATFORMTHEME`` at all.

``ranked_video_sinks`` is the convenience wrapper the UI uses: it takes a
classified session kind (``"wayland"`` / ``"xwayland_fallback"`` / ``"x11"``
/ ``"headless"``) from :func:`uxplay_gui.probe.classify_session` and
returns ``available_sinks(VIDEO_SINK_CANDIDATES)`` ordered by
:func:`uxplay_gui.probe.rank_videosinks`. Keeping it Qt-free (string in,
list out) preserves the invariant while letting the UI honour the ranking.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class SessionInfo:
    """Frozen snapshot of the display session, read once at startup."""

    session_type: str  # "wayland" | "x11" | "tty" | "generic"
    xdg_current_desktop: str  # raw XDG_CURRENT_DESKTOP
    desktops: frozenset[str]  # uppercased, colon-split
    qt_qpa_platform: str  # QT_QPA_PLATFORM honoured verbatim
    wayland_display: str
    display: str
    has_display: bool


_VALID_SESSION_TYPES = frozenset({"wayland", "x11", "tty"})


def detect_session(env: Mapping[str, str] | None = None) -> SessionInfo:
    """Read the display session from *env* (default ``os.environ``).

    ``env`` is injectable for tests; production call sites pass no
    argument and read the real process environment, exactly once at
    startup into a frozen dataclass.
    """
    source: Mapping[str, str] = os.environ if env is None else env

    raw_session = (source.get("XDG_SESSION_TYPE") or "").strip().lower()
    session_type = raw_session if raw_session in _VALID_SESSION_TYPES else "generic"

    raw_desktop = source.get("XDG_CURRENT_DESKTOP") or ""
    # Split on colon, uppercase, drop empties — handles "ubuntu:GNOME".
    desktops = frozenset(
        part.strip().upper() for part in raw_desktop.split(":") if part.strip()
    )

    qt_qpa_platform = source.get("QT_QPA_PLATFORM") or ""
    wayland_display = source.get("WAYLAND_DISPLAY") or ""
    display = source.get("DISPLAY") or ""
    has_display = bool(wayland_display or display)

    return SessionInfo(
        session_type=session_type,
        xdg_current_desktop=raw_desktop,
        desktops=desktops,
        qt_qpa_platform=qt_qpa_platform,
        wayland_display=wayland_display,
        display=display,
        has_display=has_display,
    )


def is_hyprland(info: SessionInfo) -> bool:
    """Whether *info* indicates a Hyprland session (SPEC.md §3.7).

    Checks ``HYPRLAND`` membership in the colon-split, uppercased
    ``XDG_CURRENT_DESKTOP`` set, so ``"Hyprland"``, ``"HYPRLAND:GNOME"``
    and ``"ubuntu:Hyprland"`` all match.
    """
    return "HYPRLAND" in info.desktops


def is_xwayland_fallback(info: SessionInfo, platform_name: str) -> bool:
    """Whether Qt is running via XWayland on a Wayland session.

    True iff ``XDG_SESSION_TYPE == "wayland"`` but Qt's
    ``platformName() == "xcb"`` (SPEC.md §3.4). Suppressed when the user
    has forced ``QT_QPA_PLATFORM`` (honour, don't warn), because a manual
    ``QT_QPA_PLATFORM=xcb`` is intentional.
    """
    if info.qt_qpa_platform:
        return False
    return info.session_type == "wayland" and platform_name == "xcb"


def xwayland_diagnostic(info: SessionInfo, platform_name: str) -> str | None:
    """One-line diagnostic for the About/Diagnostics surface, or None.

    Returns a human-readable warning when :func:`is_xwayland_fallback` is
    true, otherwise ``None``. Suppressed when ``QT_QPA_PLATFORM`` is set.
    """
    if is_xwayland_fallback(info, platform_name):
        return (
            "XWayland fallback: XDG_SESSION_TYPE=wayland but Qt platform is "
            "'xcb' (qt6-wayland may be missing; videosink advice differs)"
        )
    return None


def ranked_video_sinks(session_kind: str) -> list[str]:
    """Order ``VIDEO_SINK_CANDIDATES`` for *session_kind*.

    Thin wrapper around :func:`uxplay_gui.probe.available` +
    :func:`uxplay_gui.probe.rank_videosinks` that keeps the convenience
    name the Lane D spec asks for while staying Qt-free (string in, list
    out). ``session_kind`` is one of ``"wayland"``, ``"xwayland_fallback"``,
    ``"x11"``, ``"headless"`` (or anything else → headless fallback).
    """
    from uxplay_gui.probe import VIDEO_SINK_CANDIDATES, available, rank_videosinks

    sinks = available(VIDEO_SINK_CANDIDATES)
    return rank_videosinks(sinks, session_kind)


def ranked_video_sinks_for_session(info: SessionInfo, platform_name: str) -> list[str]:
    """Rank sinks for a full :class:`SessionInfo` plus Qt ``platformName()``.

    Classifies via :func:`uxplay_gui.probe.classify_session` then delegates
    to :func:`ranked_video_sinks`. The platform name is a plain string so
    this stays Qt-free; the caller obtains it from ``QApplication.platformName()``.
    """
    from uxplay_gui.probe import classify_session

    kind = classify_session(
        platform_name=platform_name,
        session_type=info.session_type,
        has_display=info.has_display,
    )
    return ranked_video_sinks(kind)
