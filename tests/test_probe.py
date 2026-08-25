"""Tests for uxplay_gui.probe.

The fixture is a real checked-in `gst-inspect-1.0` capture (1439 lines,
including the real typefindfunctions MIME-type entries that must not
pollute a candidate match), not a synthetic sample.
"""

from __future__ import annotations

from pathlib import Path

from uxplay_gui.probe import (
    AUDIO_SINK_CANDIDATES,
    H264_DECODER_CANDIDATES,
    VIDEO_SINK_CANDIDATES,
    available,
    classify_session,
    extract_element_names,
    rank_videosinks,
)

FIXTURE = (Path(__file__).parent / "fixtures" / "gst-inspect-1.0.txt").read_text()


def test_extracts_real_element_names() -> None:
    names = extract_element_names(FIXTURE)
    assert "autovideosink" in names
    assert "waylandsink" in names
    assert "pulsesink" in names
    assert "avdec_h264" in names


def test_mime_type_entries_are_filtered_out() -> None:
    # PLAN.md S:1.8 — typefindfunctions contributes ~173 MIME-type "names"
    # like "video/mpegts" that must never be treated as element names.
    names = extract_element_names(FIXTURE)
    assert not any("/" in n for n in names)
    assert "video/mpegts" not in names
    assert "application/dash+xml" not in names


def test_extract_ignores_lines_without_two_colons() -> None:
    assert extract_element_names("not a valid line\nalso: not valid\n") == set()


def test_extract_handles_empty_input() -> None:
    assert extract_element_names("") == set()


def test_available_filters_synthetic_candidates() -> None:
    names = extract_element_names(FIXTURE)
    result = [c for c in VIDEO_SINK_CANDIDATES if c in names]
    assert "autovideosink" in result
    assert "gtksink" not in VIDEO_SINK_CANDIDATES  # never offered (SPEC.md S:2.4)


def test_available_returns_installed_candidates_from_real_machine() -> None:
    # Exercises the real installed_elements() path (with its own cache),
    # not the fixture -- this machine really does have these sinks.
    result = available(VIDEO_SINK_CANDIDATES)
    assert "autovideosink" in result
    audio_result = available(AUDIO_SINK_CANDIDATES)
    assert "pulsesink" in audio_result
    decoder_result = available(H264_DECODER_CANDIDATES)
    assert "avdec_h264" in decoder_result


def test_available_fails_open_when_probe_returns_nothing(monkeypatch) -> None:
    monkeypatch.setattr("uxplay_gui.probe.installed_elements", lambda: set())
    assert available(VIDEO_SINK_CANDIDATES) == list(VIDEO_SINK_CANDIDATES)


def test_classify_session_headless_when_no_display() -> None:
    assert classify_session(platform_name="wayland", session_type="wayland", has_display=False) == (
        "headless"
    )


def test_classify_session_wayland() -> None:
    assert (
        classify_session(platform_name="wayland", session_type="wayland", has_display=True)
        == "wayland"
    )


def test_classify_session_xwayland_fallback() -> None:
    assert (
        classify_session(platform_name="xcb", session_type="wayland", has_display=True)
        == "xwayland_fallback"
    )


def test_classify_session_x11() -> None:
    assert classify_session(platform_name="xcb", session_type="x11", has_display=True) == "x11"


def test_rank_videosinks_wayland_prefers_waylandsink() -> None:
    available_sinks = ["autovideosink", "glimagesink", "waylandsink", "ximagesink"]
    ranked = rank_videosinks(available_sinks, "wayland")
    assert ranked[0] == "waylandsink"
    assert ranked[1] == "glimagesink"
    assert "ximagesink" in ranked  # not dropped, just unranked -> appended


def test_rank_videosinks_x11_prefers_xvimagesink() -> None:
    available_sinks = ["autovideosink", "xvimagesink"]
    ranked = rank_videosinks(available_sinks, "x11")
    assert ranked[0] == "xvimagesink"


def test_rank_videosinks_headless_prefers_autovideosink() -> None:
    ranked = rank_videosinks(["waylandsink", "autovideosink"], "headless")
    assert ranked[0] == "autovideosink"


def test_rank_videosinks_never_drops_an_available_sink() -> None:
    available_sinks = ["fakevideosink", "kmssink", "waylandsink"]
    ranked = rank_videosinks(available_sinks, "wayland")
    assert set(ranked) == set(available_sinks)
