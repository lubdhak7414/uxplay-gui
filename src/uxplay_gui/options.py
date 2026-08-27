"""Sink candidates for the six flags Simple and Advanced pages share.

No Qt import. The probe and its cache live in probe.py; this module
re-exports the pieces `option_widgets.py` needs under their original names,
plus the two "no sink" sentinel labels the sink-combo widgets use.
"""

from __future__ import annotations

from uxplay_gui.probe import AUDIO_SINK_CANDIDATES, VIDEO_SINK_CANDIDATES, ranked_video_sinks
from uxplay_gui.probe import available as available_sinks

__all__ = [
    "AUDIO_SINK_CANDIDATES",
    "NO_AUDIO",
    "NO_VIDEO",
    "VIDEO_SINK_CANDIDATES",
    "available_sinks",
    "ranked_video_sinks",
]

NO_VIDEO = "No video (audio only)"
NO_AUDIO = "No audio"
