"""Probe gst-inspect-1.0 for installed GStreamer elements.

No Qt import, ever. PLAN.md S:1.8's corrections over the naive approach:

- Filter extracted names to ``^[a-z0-9_.-]+$``. The raw listing includes
  roughly 173 MIME-type entries from ``typefindfunctions`` (e.g.
  "video/mpegts"), which would otherwise pollute any "list everything"
  surface even though they never collide with a real candidate name.
- Add the documented audiosink candidates (the Simple page's Audio combo
  needs them; §2.4 only probed videosinks and h264 decoders).
- Key the cache on gst-inspect-1.0's version plus the plugin directory's
  mtime, not a static assumption, so a newly installed plugin package is
  picked up without a manual cache-bust, and a corrupt cache entry is
  reparsed rather than crashing anything.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess

from uxplay_gui import _cache

_NAME_RE = re.compile(r"^[a-z0-9_.-]+$")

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
H264_DECODER_CANDIDATES = (
    "avdec_h264",
    "vaapih264dec",
    "nvh264dec",
    "v4l2h264dec",
    "openh264dec",
    "vulkanh264dec",
)

_DEFAULT_PLUGIN_DIR = "/usr/lib/gstreamer-1.0"


def extract_element_names(gst_inspect_output: str) -> set[str]:
    """Extract element names from plain `gst-inspect-1.0` output.

    Each line is "plugin:  elementname: Human Description"; a MIME-type
    entry from typefindfunctions looks the same shape but its "name"
    contains a slash, which the filter below rejects.
    """
    names: set[str] = set()
    for line in gst_inspect_output.splitlines():
        if line.count(":") < 2:
            continue
        name = line.split(":")[1].strip()
        if _NAME_RE.match(name):
            names.add(name)
    return names


def _plugin_dir_mtime() -> float:
    dirs = [_DEFAULT_PLUGIN_DIR]
    extra = os.environ.get("GST_PLUGIN_PATH")
    if extra:
        dirs = extra.split(os.pathsep) + dirs
    newest = 0.0
    for d in dirs:
        try:
            newest = max(newest, os.stat(d).st_mtime)
        except OSError:
            continue
    return newest


def _gst_inspect_version() -> str:
    try:
        proc = subprocess.run(
            ["gst-inspect-1.0", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip()


def _cache_key() -> str:
    raw = f"{_gst_inspect_version()}-{_plugin_dir_mtime()}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def installed_elements() -> set[str]:
    """All gst-inspect-1.0 element names, cached until the plugin
    directory's mtime or gst-inspect-1.0's version changes."""
    cache_path = _cache.cache_dir() / f"probe-{_cache_key()}.json"
    cached = _cache.read(cache_path)
    if isinstance(cached, list) and all(isinstance(n, str) for n in cached):
        return set(cached)

    try:
        proc = subprocess.run(
            ["gst-inspect-1.0"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    names = extract_element_names(proc.stdout)
    _cache.write(cache_path, sorted(names))
    return names


def available(candidates: tuple[str, ...]) -> list[str]:
    """Filter a candidate list down to elements actually installed.

    Fails open: if the probe can't run at all, offer every candidate
    rather than blocking the UI on a missing gst-inspect-1.0.
    """
    names = installed_elements()
    if not names:
        return list(candidates)
    return [c for c in candidates if c in names]


# -- session-aware videosink ranking (SPEC.md S:3.7) ------------------------

_RANK_TABLE = {
    "wayland": ("waylandsink", "glimagesink", "autovideosink"),
    "xwayland_fallback": ("glimagesink", "xvimagesink", "ximagesink", "autovideosink"),
    "x11": ("xvimagesink", "glimagesink", "ximagesink", "autovideosink"),
    "headless": ("autovideosink",),
}


def classify_session(*, platform_name: str, session_type: str, has_display: bool) -> str:
    """Classify the display session from facts the caller already knows.

    Pure function: `platform_name` is Qt's `QApplication.platformName()`,
    but this module never imports Qt itself -- the caller passes it in.
    """
    if not has_display:
        return "headless"
    if platform_name == "wayland":
        return "wayland"
    if platform_name == "xcb" and session_type == "wayland":
        return "xwayland_fallback"
    return "x11"


def rank_videosinks(available_sinks: list[str], session: str) -> list[str]:
    """Order available sinks by the session heuristic, keeping any sink
    not in the preference table at the end rather than dropping it."""
    order = _RANK_TABLE.get(session, _RANK_TABLE["headless"])
    ranked = [s for s in order if s in available_sinks]
    remaining = [s for s in available_sinks if s not in ranked]
    return ranked + remaining


def ranked_video_sinks(session: str) -> list[str]:
    """Convenience: ``available(VIDEO_SINK_CANDIDATES)`` ordered for *session*.

    Thin wrapper so call sites and tests can spell
    ``ranked_video_sinks("wayland")`` instead of threading the available
    list manually. ``session`` is one of ``"wayland"``,
    ``"xwayland_fallback"``, ``"x11"``, ``"headless"`` (else headless).
    """
    sinks = available(VIDEO_SINK_CANDIDATES)
    return rank_videosinks(sinks, session)
