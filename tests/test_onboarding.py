from __future__ import annotations

from unittest.mock import patch

from uxplay_gui.onboarding import (
    check_firewall,
    check_stdbuf_binary,
    check_uxplay_binary,
    check_video_decode,
)


def test_check_uxplay_binary_present() -> None:
    with patch("shutil.which", return_value="/usr/bin/uxplay"):
        assert check_uxplay_binary() is None


def test_check_uxplay_binary_missing_gives_command() -> None:
    with patch("shutil.which", return_value=None):
        blocker = check_uxplay_binary()
        assert blocker is not None
        assert "pacman" in blocker.command


def test_check_stdbuf_binary_missing_gives_command() -> None:
    with patch("shutil.which", return_value=None):
        blocker = check_stdbuf_binary()
        assert blocker is not None
        assert "coreutils" in blocker.command


def test_check_video_decode_ok_when_sink_and_decoder_present() -> None:
    with patch("uxplay_gui.onboarding.available_sinks", return_value=["autovideosink"]):
        assert check_video_decode() is None


def test_check_video_decode_blocks_when_nothing_available() -> None:
    with (
        patch("uxplay_gui.onboarding.available_sinks", return_value=[]),
        patch("shutil.which", return_value="/usr/bin/gst-inspect-1.0"),
    ):
        blocker = check_video_decode()
        assert blocker is not None
        assert "gst-libav" in blocker.command


def test_check_video_decode_blocks_when_gstreamer_missing() -> None:
    with (
        patch("uxplay_gui.onboarding.available_sinks", return_value=[]),
        patch("shutil.which", return_value=None),
    ):
        blocker = check_video_decode()
        assert blocker is not None
        assert "gstreamer" in blocker.command


def test_check_firewall_none_when_ufw_absent() -> None:
    with patch("shutil.which", return_value=None):
        assert check_firewall() is None


def test_check_firewall_none_when_inactive() -> None:
    class Result:
        stdout = "inactive\n"

    with (
        patch("shutil.which", return_value="/usr/bin/ufw"),
        patch("subprocess.run", return_value=Result()),
    ):
        assert check_firewall() is None


def test_check_firewall_blocks_when_active() -> None:
    class Result:
        stdout = "active\n"

    with (
        patch("shutil.which", return_value="/usr/bin/ufw"),
        patch("subprocess.run", return_value=Result()),
    ):
        blocker = check_firewall()
        assert blocker is not None
        assert "ufw allow" in blocker.command
        assert "5353/udp" in blocker.command
