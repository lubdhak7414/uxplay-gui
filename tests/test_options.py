from __future__ import annotations

from uxplay_gui.options import AUDIO_SINK_CANDIDATES, VIDEO_SINK_CANDIDATES, available_sinks

# available_sinks is now probe.available (cached, mtime-aware, MIME-filtered)
# re-exported under its original name -- its own behavior is covered by
# tests/test_probe.py against a real gst-inspect-1.0 capture. These tests
# just confirm the re-export points at the real thing. rc-Option building
# for all flags (including these six) now goes through
# advanced_options.build_advanced_options, covered by test_advanced_options.py.


def test_available_sinks_is_the_real_probe_and_offers_installed_sinks() -> None:
    result = available_sinks(VIDEO_SINK_CANDIDATES)
    assert "autovideosink" in result


def test_available_sinks_never_offers_a_non_candidate() -> None:
    result = available_sinks(AUDIO_SINK_CANDIDATES)
    assert set(result) <= set(AUDIO_SINK_CANDIDATES)
