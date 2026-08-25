"""First-run and check-failure detection: copy-pasteable commands only.

No Qt import. Per the project goal: onboarding is detection plus a
copy-pasteable command for each hard blocker, and this app must never run
sudo, toggle ufw, or start/stop avahi itself.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

from uxplay_gui.options import VIDEO_SINK_CANDIDATES, available_sinks

H264_DECODER_CANDIDATES = (
    "avdec_h264",
    "vaapih264dec",
    "nvh264dec",
    "v4l2h264dec",
    "openh264dec",
    "vulkanh264dec",
)

FIREWALL_HINT_COMMAND = (
    "sudo ufw allow 35000:35002/tcp && "
    "sudo ufw allow 35000:35002/udp && "
    "sudo ufw allow 5353/udp"
)


@dataclass(frozen=True)
class Blocker:
    title: str
    detail: str
    command: str | None


def check_uxplay_binary() -> Blocker | None:
    if shutil.which("uxplay"):
        return None
    return Blocker(
        title="uxplay is not installed",
        detail="The uxplay AirPlay server was not found on PATH.",
        command="sudo pacman -S uxplay",
    )


def check_stdbuf_binary() -> Blocker | None:
    if shutil.which("stdbuf"):
        return None
    return Blocker(
        title="stdbuf is not installed",
        detail="stdbuf (from coreutils) is required to see uxplay's log "
        "output live instead of only after it exits.",
        command="sudo pacman -S coreutils",
    )


def check_video_decode() -> Blocker | None:
    """No usable video sink AND no h264 decoder means mirroring can't work."""
    sinks = available_sinks(VIDEO_SINK_CANDIDATES)
    decoders = available_sinks(H264_DECODER_CANDIDATES)
    if sinks and decoders:
        return None
    if shutil.which("gst-inspect-1.0") is None:
        return Blocker(
            title="GStreamer is not installed",
            detail="Video mirroring needs GStreamer and its plugins.",
            command="sudo pacman -S gstreamer gst-plugins-base gst-plugins-good",
        )
    return Blocker(
        title="No usable video decoder or sink found",
        detail="gst-libav provides a software H.264 decoder that works "
        "everywhere; gst-plugins-bad-libs adds VA-API hardware decode.",
        command="sudo pacman -S gst-libav gst-plugins-bad-libs",
    )


def check_firewall() -> Blocker | None:
    """Detect an active firewall. Never toggles it — copy-pasteable only."""
    if shutil.which("ufw") is None:
        return None
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "ufw"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.stdout.strip() != "active":
        return None
    return Blocker(
        title="A firewall (ufw) is active",
        detail="If your iPhone can't find this Mac, open the ports uxplay "
        "uses. (Tick \"Fixed network port\" first for the exact port "
        "numbers; this is the default range.)",
        command=FIREWALL_HINT_COMMAND,
    )


def check_all() -> list[Blocker]:
    checks = (check_uxplay_binary, check_stdbuf_binary, check_video_decode, check_firewall)
    return [b for b in (check() for check in checks) if b is not None]
