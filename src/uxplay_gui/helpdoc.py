"""Parse `uxplay -h` output into a table of options.

No Qt import, ever. This is the project's one structural bet: parsing
human-readable help prose as an interface (SPEC.md S:2.3, S:9.1). It must
fail safe — on anything it cannot make sense of, `parse()` returns an
empty list rather than raising, and the caller enters degraded mode.
"""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass, field
from enum import Enum

from uxplay_gui import _cache

FIELD_WIDTH = 10
_FLAG_RE = re.compile(r"^-([A-Za-z0-9]+)")
_ENUM_RE = re.compile(r"^\{(.*)\}$")

# Flags whose presence (with the right arity) is checked as a sanity gate
# before trusting a parse (SPEC.md S:9.1).
_SANITY_FLAGS = ("n", "vs", "p")
_MIN_OPTIONS = 20


class Arity(Enum):
    NONE = "none"
    OPTIONAL = "optional"
    REQUIRED = "required"
    ENUM = "enum"


def merge_arity(a: Arity, b: Arity) -> Arity:
    """PLAN.md S:1.2 — two different arities for one flag means OPTIONAL,
    not a union of hint strings (unreachable: -p's hints are {NONE,
    REQUIRED} and OPTIONAL is not a member of that set)."""
    return a if a is b else Arity.OPTIONAL


@dataclass
class OptionSpec:
    flag: str
    description: str
    arity: Arity
    enum_values: tuple[str, ...] = field(default_factory=tuple)


def _classify_hint(hint: str) -> tuple[Arity, tuple[str, ...]]:
    if hint == "":
        return Arity.NONE, ()
    enum_match = _ENUM_RE.match(hint)
    if enum_match:
        values = tuple(v.strip() for v in enum_match.group(1).split("|") if v.strip())
        return Arity.ENUM, values
    if hint.startswith("[") and hint.endswith("]"):
        return Arity.OPTIONAL, ()
    return Arity.REQUIRED, ()


def _split_head(line: str) -> tuple[str, str] | None:
    """Split one column-0 option line into (flag, argument hint)."""
    field_text = line[:FIELD_WIDTH]
    match = _FLAG_RE.match(field_text)
    if not match:
        return None
    flag = match.group(1)
    hint = field_text[len(flag) + 1 :].strip()
    return flag, hint


def parse(text: str) -> list[OptionSpec]:
    """Parse `uxplay -h` output. Never raises; returns [] on anything odd."""
    try:
        return _parse(text)
    except Exception:  # noqa: BLE001 -- fail safe on anything, never raise
        return []


def _parse(text: str) -> list[OptionSpec]:
    lines = text.splitlines()
    try:
        start = lines.index("Options:") + 1
    except ValueError:
        return []

    # (flag, hint, description) per physical entry, before merging duplicates
    entries: list[tuple[str, str, str]] = []
    for line in lines[start:]:
        if line.startswith("-"):
            head = _split_head(line)
            if head is None:
                break
            flag, hint = head
            entries.append((flag, hint, line[FIELD_WIDTH:]))
        elif line.startswith(" ") and entries:
            last_flag, last_hint, last_desc = entries[-1]
            entries[-1] = (last_flag, last_hint, last_desc + " " + line.strip())
        else:
            break

    merged: dict[str, OptionSpec] = {}
    for flag, hint, description in entries:
        arity, enum_values = _classify_hint(hint)
        if flag not in merged:
            merged[flag] = OptionSpec(flag, description.strip(), arity, enum_values)
            continue
        existing = merged[flag]
        merged[flag] = OptionSpec(
            flag,
            f"{existing.description} {description.strip()}".strip(),
            merge_arity(existing.arity, arity),
            existing.enum_values or enum_values,
        )

    return list(merged.values())


def is_plausible(options: list[OptionSpec]) -> bool:
    """SPEC.md S:9.1's runtime sanity gate: a known set of long-lived flags
    must be present, and there must be enough options that this looks like
    a real parse rather than a truncated or malformed one."""
    if len(options) < _MIN_OPTIONS:
        return False
    flags = {o.flag for o in options}
    return all(f in flags for f in _SANITY_FLAGS)


def _options_to_cache(options: list[OptionSpec]) -> list[dict[str, object]]:
    return [
        {
            "flag": o.flag,
            "description": o.description,
            "arity": o.arity.value,
            "enum_values": list(o.enum_values),
        }
        for o in options
    ]


def _options_from_cache(cached: object) -> list[OptionSpec] | None:
    if not isinstance(cached, list):
        return None
    try:
        return [
            OptionSpec(o["flag"], o["description"], Arity(o["arity"]), tuple(o["enum_values"]))
            for o in cached
        ]
    except (KeyError, TypeError, ValueError):
        return None


def _binary_cache_key(uxplay_bin: str) -> str | None:
    """PLAN.md S:1.8 — key on mtime+size, not `uxplay -v`'s version string,
    since a locally patched build can carry the same version string."""
    try:
        st = os.stat(uxplay_bin)
    except OSError:
        return None
    return f"{st.st_mtime_ns}-{st.st_size}"


def run_and_parse(uxplay_bin: str) -> list[OptionSpec]:
    """Run `uxplay -h`, parse it, and fail safe to [] on any problem at all
    (missing binary, timeout, unparseable output, or an implausible parse)."""
    key = _binary_cache_key(uxplay_bin)
    cache_path = _cache.cache_dir() / f"helpdoc-{key}.json" if key else None
    if cache_path is not None:
        cached_options = _options_from_cache(_cache.read(cache_path))
        if cached_options is not None and is_plausible(cached_options):
            return cached_options

    try:
        proc = subprocess.run(
            [uxplay_bin, "-h"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    options = parse(proc.stdout)
    if not is_plausible(options):
        return []
    if cache_path is not None:
        _cache.write(cache_path, _options_to_cache(options))
    return options


# A small, hand-written map from flag to a concrete widget type, for the
# handful of options worth a nicer control than a QLineEdit. Deliberately
# not derived from the hint text (SPEC.md S:2.3: "n" vs "x" vs "l[:h]" is
# not a reliable convention across flags).
TYPE_HINTS: dict[str, str] = {
    "n": "line_edit",
    "nh": "checkbox",
    "pin": "pin",
    "vs": "combo_videosink",
    "as": "combo_audiosink",
    "p": "port_spinbox",
    "fps": "int_spinbox",
    "d": "checkbox",
    "fs": "checkbox",
    "h265": "checkbox",
    "nc": "checkbox",
    "srgb": "checkbox",
    "scrsv": "checkbox",
    "f": "enum_combo",
    "r": "enum_combo",
    "restrict": "checkbox",
}
