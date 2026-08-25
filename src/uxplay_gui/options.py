"""Phase 0's six hardcoded simple-page options.

No Qt import. Sink candidates and the installed-elements probe now live in
probe.py (Phase 1's properly-built version, cached and mtime-aware); this
module re-exports them under their original names so callers are
unaffected, and keeps only what is genuinely Phase-0-specific: the
six-flag rc-option builder.
"""

from __future__ import annotations

from uxplay_gui.probe import AUDIO_SINK_CANDIDATES, VIDEO_SINK_CANDIDATES
from uxplay_gui.probe import available as available_sinks
from uxplay_gui.rcfile import Option

__all__ = [
    "AUDIO_SINK_CANDIDATES",
    "NO_AUDIO",
    "NO_VIDEO",
    "VIDEO_SINK_CANDIDATES",
    "available_sinks",
    "build_options",
]

NO_VIDEO = "No video (audio only)"
NO_AUDIO = "No audio"


def build_options(
    *,
    name: str,
    add_hostname: bool,
    require_pin: bool,
    pin: str,
    video_sink: str | None,
    audio_sink: str | None,
    use_fixed_port: bool,
    port: int,
) -> list[Option]:
    """Build the rc-file options for the six simple-page fields.

    `video_sink`/`audio_sink` of None means "no video"/"no audio" (`-vs 0` /
    `-as 0`). A port of 0 with `use_fixed_port=False` omits `-p` entirely,
    letting UxPlay pick its own default port range.
    """
    options = [Option("n", name, required=True)]
    if not add_hostname:
        options.append(Option("nh", "", required=False))
    if require_pin:
        options.append(Option("pin", pin, required=False))
    options.append(Option("vs", video_sink if video_sink else "0", required=True))
    options.append(Option("as", audio_sink if audio_sink else "0", required=True))
    if use_fixed_port:
        options.append(Option("p", str(port), required=True))
    return options
