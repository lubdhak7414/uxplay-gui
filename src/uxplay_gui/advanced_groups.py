"""Flag -> Advanced-page group, hand-written (SPEC.md S:4.3).

The only per-option data this project maintains. A flag missing from this
dict is not a bug: it lands in "Uncategorized", which is how a brand-new
upstream option gets a working widget with zero code changes (PLAN.md's
option-growth-is-additive amendment, S:1.8's reasoning applies here too).

No Qt import.
"""

from __future__ import annotations

UNCATEGORIZED = "Uncategorized"

_GROUPS: dict[str, tuple[str, ...]] = {
    "Video": (
        "h265",
        "s",
        "fps",
        "vd",
        "vp",
        "vc",
        "avdec",
        "v4l2",
        "f",
        "r",
        "fs",
        "o",
        "bt709",
        "srgb",
        "nc",
        "nofreeze",
        "scrsv",
    ),
    "Audio": ("al", "db", "vol", "taper", "async", "vsync"),
    "Network and clients": (
        "p",
        "m",
        "reset",
        "nohold",
        "restrict",
        "allow",
        "block",
        "pw",
        "reg",
        "key",
        "dacp",
    ),
    "Recording and diagnostics": ("mp4", "vdmp", "admp", "FPSdata", "d"),
}

# Meta flags that are not GUI-relevant options at all (help/version/the
# GUI's own -rc plumbing) and must never get an Advanced-page widget.
EXCLUDED_FLAGS = frozenset({"h", "v", "rc"})

GROUP_ORDER: tuple[str, ...] = (
    "Video",
    "Audio",
    "Network and clients",
    "Recording and diagnostics",
    UNCATEGORIZED,
)

_FLAG_TO_GROUP: dict[str, str] = {flag: group for group, flags in _GROUPS.items() for flag in flags}


def group_for(flag: str) -> str:
    return _FLAG_TO_GROUP.get(flag, UNCATEGORIZED)
