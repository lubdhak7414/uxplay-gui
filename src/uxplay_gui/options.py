"""Phase 0's six hardcoded simple-page options.

No Qt import. Static tuples per PLAN.md Phase 0 step 3 — no `-h` parser and
no full probe yet, just the documented candidate sink lists filtered
against a single `gst-inspect-1.0` presence check so the combo boxes never
offer an element that is not installed (measured absent: `gtksink`,
`vaapisink`, despite both being in UxPlay's own help text).
"""

from __future__ import annotations

import subprocess
from functools import lru_cache

from uxplay_gui.rcfile import Option

# Documented candidates (SPEC.md S:2.4, PLAN.md S:1.8) — presence on this
# machine is checked at runtime, never assumed.
VIDEO_SINK_CANDIDATES = (
    "autovideosink",
    "waylandsink",
    "glimagesink",
    "ximagesink",
    "xvimagesink",
    "kmssink",
    "fbdevsink",
    "fakevideosink",
)
AUDIO_SINK_CANDIDATES = (
    "pulsesink",
    "alsasink",
    "pipewiresink",
    "jackaudiosink",
    "osssink",
    "oss4sink",
)

NO_VIDEO = "No video (audio only)"
NO_AUDIO = "No audio"


def _extract_element_names(gst_inspect_output: str) -> set[str]:
    return {
        line.split(":")[1].strip()
        for line in gst_inspect_output.splitlines()
        if line.count(":") >= 2
    }


@lru_cache(maxsize=1)
def _gst_inspect_output() -> str:
    try:
        proc = subprocess.run(
            ["gst-inspect-1.0"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout


def available_sinks(candidates: tuple[str, ...], gst_inspect_output: str | None = None) -> list[str]:
    """Filter a candidate list down to elements actually installed."""
    output = _gst_inspect_output() if gst_inspect_output is None else gst_inspect_output
    if not output:
        # gst-inspect-1.0 missing or failed: offer everything and let
        # UxPlay's own error, if any, be the signal — never block the UI.
        return list(candidates)
    names = _extract_element_names(output)
    return [c for c in candidates if c in names]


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
