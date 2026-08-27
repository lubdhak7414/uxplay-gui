"""Lane D: session detection, Hyprland helper, and ranked sink tests."""

from __future__ import annotations

import pytest

from uxplay_gui.probe import classify_session, rank_videosinks
from uxplay_gui.session import (
    SessionInfo,
    detect_session,
    is_hyprland,
    is_xwayland_fallback,
    ranked_video_sinks,
    ranked_video_sinks_for_session,
    xwayland_diagnostic,
)

# -- helpers ---------------------------------------------------------------


def _clear_session_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "XDG_SESSION_TYPE",
        "XDG_CURRENT_DESKTOP",
        "QT_QPA_PLATFORM",
        "WAYLAND_DISPLAY",
        "DISPLAY",
    ):
        monkeypatch.delenv(var, raising=False)


# -- detect_session --------------------------------------------------------


def test_detect_session_defaults_to_generic_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_session_env(monkeypatch)
    info = detect_session()
    assert info.session_type == "generic"
    assert info.desktops == frozenset()
    assert info.has_display is False
    assert info.qt_qpa_platform == ""


def test_detect_session_wayland_x11_tty_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    for raw, expected in [("wayland", "wayland"), ("WAYLAND", "wayland"), (" Wayland ", "wayland")]:
        monkeypatch.setenv("XDG_SESSION_TYPE", raw)
        assert detect_session().session_type == expected
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert detect_session().session_type == "x11"
    monkeypatch.setenv("XDG_SESSION_TYPE", "X11")
    assert detect_session().session_type == "x11"
    monkeypatch.setenv("XDG_SESSION_TYPE", "tty")
    assert detect_session().session_type == "tty"
    # unknown -> generic
    monkeypatch.setenv("XDG_SESSION_TYPE", "bogus")
    assert detect_session().session_type == "generic"
    monkeypatch.setenv("XDG_SESSION_TYPE", "")
    assert detect_session().session_type == "generic"


def test_detect_session_colon_separated_uppercase_membership(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    info = detect_session()
    assert info.xdg_current_desktop == "ubuntu:GNOME"
    assert info.desktops == frozenset({"UBUNTU", "GNOME"})
    assert "GNOME" in info.desktops
    assert "UBUNTU" in info.desktops
    # single
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert detect_session().desktops == frozenset({"KDE"})
    # multiple with Hyprland
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland:GNOME")
    assert detect_session().desktops == frozenset({"HYPRLAND", "GNOME"})
    # case insensitive
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "hyprland")
    assert "HYPRLAND" in detect_session().desktops
    # empty parts ignored
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE::GNOME:")
    assert detect_session().desktops == frozenset({"KDE", "GNOME"})


def test_is_hyprland_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "Hyprland")
    assert is_hyprland(detect_session()) is True
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "HYPRLAND:GNOME")
    assert is_hyprland(detect_session()) is True
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "ubuntu:GNOME")
    assert is_hyprland(detect_session()) is False
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "")
    assert is_hyprland(detect_session()) is False
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")
    assert is_hyprland(detect_session()) is False


def test_has_display_from_wayland_or_x(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert detect_session().has_display is True
    assert detect_session().wayland_display == "wayland-0"
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("DISPLAY", ":0")
    assert detect_session().has_display is True
    assert detect_session().display == ":0"
    _clear_session_env(monkeypatch)
    assert detect_session().has_display is False
    # both set
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("DISPLAY", ":0")
    assert detect_session().has_display is True


def test_tty_no_display_headless(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_SESSION_TYPE", "tty")
    # no display -> headless
    info = detect_session()
    assert info.session_type == "tty"
    assert info.has_display is False
    assert (
        classify_session(
            platform_name="xcb", session_type=info.session_type, has_display=info.has_display
        )
        == "headless"
    )
    assert (
        classify_session(
            platform_name="wayland", session_type=info.session_type, has_display=info.has_display
        )
        == "headless"
    )
    # tty with display (unlikely but) -> not headless, falls to x11 via classify_session else
    monkeypatch.setenv("DISPLAY", ":0")
    info2 = detect_session()
    assert info2.has_display is True
    assert (
        classify_session(platform_name="xcb", session_type=info2.session_type, has_display=True)
        == "x11"
    )


def test_honor_qt_qpa_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")
    info = detect_session()
    assert info.qt_qpa_platform == "xcb"
    # when forced, xwayland fallback is suppressed
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    info2 = detect_session()
    assert is_xwayland_fallback(info2, platform_name="xcb") is False
    assert xwayland_diagnostic(info2, platform_name="xcb") is None
    # without forced, it triggers
    monkeypatch.setenv("QT_QPA_PLATFORM", "")
    info3 = detect_session()
    assert is_xwayland_fallback(info3, platform_name="xcb") is True
    assert xwayland_diagnostic(info3, platform_name="xcb") is not None
    assert "XWayland fallback" in xwayland_diagnostic(info3, platform_name="xcb")  # type: ignore[operator]


def test_xwayland_fallback_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("QT_QPA_PLATFORM", "")
    info = detect_session()
    assert is_xwayland_fallback(info, platform_name="xcb") is True
    assert is_xwayland_fallback(info, platform_name="wayland") is False
    # x11 session not fallback
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    info2 = detect_session()
    assert is_xwayland_fallback(info2, platform_name="xcb") is False
    # generic not fallback
    monkeypatch.setenv("XDG_SESSION_TYPE", "generic")
    info3 = detect_session()
    assert is_xwayland_fallback(info3, platform_name="xcb") is False


def test_session_info_is_frozen() -> None:
    info = SessionInfo(
        session_type="wayland",
        xdg_current_desktop="Hyprland",
        desktops=frozenset({"HYPRLAND"}),
        qt_qpa_platform="",
        wayland_display="wayland-0",
        display="",
        has_display=True,
    )
    with pytest.raises((AttributeError, TypeError)):
        info.session_type = "x11"  # type: ignore[misc]


def test_session_module_is_qt_free() -> None:
    # Verify the file never imports Qt — the project's most important testability invariant.
    # Docstrings may *mention* QIcon/QApplication for rationale, but must not import them.
    from pathlib import Path

    text = (Path(__file__).parent.parent / "src" / "uxplay_gui" / "session.py").read_text()
    assert "from PySide6" not in text
    assert "import PySide6" not in text
    assert "from PyQt" not in text
    assert "import PyQt" not in text
    # Must not read QT_QPA_PLATFORMTHEME as env (PLAN §1.4)
    assert 'QT_QPA_PLATFORMTHEME"' not in text
    assert "QT_QPA_PLATFORMTHEME'" not in text


# -- ranked sinks ----------------------------------------------------------


def test_ranked_video_sinks_wayland_prefers_waylandsink(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["autovideosink", "glimagesink", "waylandsink", "ximagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    ranked = ranked_video_sinks("wayland")
    assert ranked[0] == "waylandsink"
    assert ranked[1] == "glimagesink"
    assert set(ranked) == set(fake_available)
    # also via probe directly
    assert rank_videosinks(fake_available, "wayland")[0] == "waylandsink"


def test_ranked_video_sinks_x11_prefers_xvimagesink(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["autovideosink", "xvimagesink", "glimagesink", "ximagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    ranked = ranked_video_sinks("x11")
    assert ranked[0] == "xvimagesink"
    # xwayland fallback has its own order
    ranked_xway = ranked_video_sinks("xwayland_fallback")
    assert ranked_xway[0] == "glimagesink"
    assert set(ranked_xway) == set(fake_available)


def test_ranked_video_sinks_headless_prefers_autovideosink(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["waylandsink", "autovideosink", "glimagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    ranked = ranked_video_sinks("headless")
    assert ranked[0] == "autovideosink"
    # generic/unknown falls to headless fallback in _RANK_TABLE.get
    ranked_generic = ranked_video_sinks("generic")
    assert ranked_generic[0] == "autovideosink"


def test_ranked_video_sinks_never_drops_unranked(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["fakevideosink", "kmssink", "waylandsink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    ranked = ranked_video_sinks("wayland")
    assert set(ranked) == set(fake_available)
    # waylandsink ranked first, others appended
    assert ranked[0] == "waylandsink"


def test_ranked_video_sinks_for_session_wayland(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["autovideosink", "waylandsink", "glimagesink", "xvimagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("QT_QPA_PLATFORM", "")
    info = detect_session()
    ranked = ranked_video_sinks_for_session(info, platform_name="wayland")
    assert ranked[0] == "waylandsink"


def test_ranked_video_sinks_for_session_x11(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["autovideosink", "xvimagesink", "glimagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setenv("DISPLAY", ":0")
    info = detect_session()
    ranked = ranked_video_sinks_for_session(info, platform_name="xcb")
    assert ranked[0] == "xvimagesink"


def test_ranked_video_sinks_for_session_headless(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_available = ["waylandsink", "autovideosink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    _clear_session_env(monkeypatch)
    monkeypatch.setenv("XDG_SESSION_TYPE", "tty")
    # no display
    info = detect_session()
    ranked = ranked_video_sinks_for_session(info, platform_name="offscreen")
    assert ranked[0] == "autovideosink"


def test_probe_ranked_video_sinks_wrapper_matches_session(monkeypatch: pytest.MonkeyPatch) -> None:
    # probe.ranked_video_sinks should be identical to session.ranked_video_sinks for same kind
    fake_available = ["autovideosink", "waylandsink", "glimagesink"]
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set(fake_available))
    from uxplay_gui.probe import ranked_video_sinks as probe_ranked

    assert probe_ranked("wayland") == ranked_video_sinks("wayland")
    assert probe_ranked("x11") == ranked_video_sinks("x11")
