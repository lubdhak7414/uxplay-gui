from __future__ import annotations

from uxplay_gui.options import (
    AUDIO_SINK_CANDIDATES,
    VIDEO_SINK_CANDIDATES,
    available_sinks,
    build_options,
)

_FAKE_GST_INSPECT = (
    "GstPipeline:  autovideosink: Auto video sink\n"
    "GstPipeline:  waylandsink: Wayland video sink\n"
    "GstPipeline:  pulsesink: Pulseaudio sink\n"
    "not a colon line at all\n"
)


def test_available_sinks_filters_to_installed() -> None:
    result = available_sinks(VIDEO_SINK_CANDIDATES, _FAKE_GST_INSPECT)
    assert result == ["autovideosink", "waylandsink"]


def test_available_sinks_excludes_uninstalled() -> None:
    result = available_sinks(AUDIO_SINK_CANDIDATES, _FAKE_GST_INSPECT)
    assert "alsasink" not in result
    assert "pulsesink" in result


def test_available_sinks_falls_back_to_all_when_probe_empty() -> None:
    result = available_sinks(VIDEO_SINK_CANDIDATES, "")
    assert result == list(VIDEO_SINK_CANDIDATES)


def test_build_options_basic() -> None:
    opts = build_options(
        name="Living Room",
        add_hostname=True,
        require_pin=False,
        pin="",
        video_sink="waylandsink",
        audio_sink="pulsesink",
        use_fixed_port=False,
        port=35000,
    )
    by_flag = {o.flag: o.value for o in opts}
    assert by_flag["n"] == "Living Room"
    assert "nh" not in by_flag
    assert "pin" not in by_flag
    assert by_flag["vs"] == "waylandsink"
    assert by_flag["as"] == "pulsesink"
    assert "p" not in by_flag


def test_build_options_no_hostname_no_video_no_audio_fixed_port() -> None:
    opts = build_options(
        name="Living Room",
        add_hostname=False,
        require_pin=True,
        pin="1234",
        video_sink=None,
        audio_sink=None,
        use_fixed_port=True,
        port=35000,
    )
    by_flag = {o.flag: o.value for o in opts}
    assert by_flag["nh"] == ""
    assert by_flag["pin"] == "1234"
    assert by_flag["vs"] == "0"
    assert by_flag["as"] == "0"
    assert by_flag["p"] == "35000"


def test_build_options_pin_required_but_empty_still_emits_bare_pin() -> None:
    # require_pin True with empty pin means "let uxplay generate one" —
    # -pin with no value is valid (arity OPTIONAL), not fatal like -n "".
    opts = build_options(
        name="Living Room",
        add_hostname=True,
        require_pin=True,
        pin="",
        video_sink="waylandsink",
        audio_sink="pulsesink",
        use_fixed_port=False,
        port=35000,
    )
    by_flag = {o.flag: o.value for o in opts}
    assert by_flag["pin"] == ""
