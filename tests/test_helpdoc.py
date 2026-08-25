"""Tests for uxplay_gui.helpdoc.

The fixture is real captured `uxplay -h` output (not hand-transcribed) from
the installed 1.73.6 binary, per SPEC.md S:8.2's stated preference.
"""

from __future__ import annotations

import shutil
import stat
from pathlib import Path

import pytest

from uxplay_gui import _cache
from uxplay_gui.helpdoc import Arity, is_plausible, merge_arity, parse, run_and_parse

FIXTURE_1_73_6 = (
    Path(__file__).parent / "fixtures" / "help" / "uxplay-1.73.6.txt"
).read_text()


def test_parses_a_plausible_number_of_options() -> None:
    options = parse(FIXTURE_1_73_6)
    assert len(options) >= 40
    assert is_plausible(options)


@pytest.mark.parametrize(
    "flag,expected_arity",
    [
        ("n", Arity.REQUIRED),
        ("nh", Arity.NONE),
        ("pin", Arity.OPTIONAL),
        ("mp4", Arity.OPTIONAL),
        ("vsync", Arity.OPTIONAL),
        ("p", Arity.OPTIONAL),
        ("nc", Arity.OPTIONAL),
        ("srgb", Arity.OPTIONAL),
        ("lang", Arity.OPTIONAL),
        ("async", Arity.OPTIONAL),
        ("vs", Arity.REQUIRED),
        ("as", Arity.REQUIRED),
        ("s", Arity.REQUIRED),
        ("d", Arity.OPTIONAL),
    ],
)
def test_known_arities(flag: str, expected_arity: Arity) -> None:
    by_flag = {o.flag: o for o in parse(FIXTURE_1_73_6)}
    assert by_flag[flag].arity is expected_arity


def test_enum_flags() -> None:
    by_flag = {o.flag: o for o in parse(FIXTURE_1_73_6)}
    assert by_flag["f"].arity is Arity.ENUM
    assert by_flag["f"].enum_values == ("H", "V", "I")
    assert by_flag["r"].arity is Arity.ENUM
    assert by_flag["r"].enum_values == ("R", "L")


def test_merged_descriptions_are_concatenated() -> None:
    by_flag = {o.flag: o for o in parse(FIXTURE_1_73_6)}
    # -lang has two physical entries; both descriptions should survive.
    assert "HLS language" in by_flag["lang"].description
    assert "undubbed" in by_flag["lang"].description


def test_a_appears_only_inside_as_description_never_at_column_0() -> None:
    # PLAN.md S:1.10 — "-a" is never a real flag in 1.73.6, only mentioned
    # inside "-as 0"'s description text.
    by_flag = {o.flag: o for o in parse(FIXTURE_1_73_6)}
    assert "a" not in by_flag


@pytest.mark.parametrize(
    "a,b,expected",
    [
        (Arity.NONE, Arity.NONE, Arity.NONE),
        (Arity.REQUIRED, Arity.REQUIRED, Arity.REQUIRED),
        (Arity.NONE, Arity.REQUIRED, Arity.OPTIONAL),
        (Arity.REQUIRED, Arity.NONE, Arity.OPTIONAL),
        (Arity.OPTIONAL, Arity.NONE, Arity.OPTIONAL),
        (Arity.ENUM, Arity.NONE, Arity.OPTIONAL),
    ],
)
def test_merge_lattice(a: Arity, b: Arity, expected: Arity) -> None:
    assert merge_arity(a, b) is expected


def test_empty_input_returns_empty_list() -> None:
    assert parse("") == []


def test_no_options_marker_returns_empty_list() -> None:
    assert parse("just some\nrandom text\nwith no marker") == []


def test_options_marker_with_nothing_after_returns_empty_list() -> None:
    assert parse("Options:") == []


def test_line_over_ten_chars_with_no_space_before_column_ten() -> None:
    # An invented 11-char flag: "-nofreezex" has no headroom before the
    # description starts, so the classifier must not crash on it.
    text = "Options:\n-nofreezexDescription runs on with no gap\n"
    options = parse(text)
    assert options == [] or options[0].flag == "nofreezex"


def test_sixty_char_line_no_space() -> None:
    text = "Options:\n" + "-x" + "y" * 58 + "\n"
    # Must not raise, regardless of what it decides to do with this line.
    parse(text)


def test_malformed_input_never_raises() -> None:
    for bad in ["\x00\x01", "Options:\n" + "-" * 500, "Options:\n \n \n", None]:
        if bad is None:
            continue
        parse(bad)  # must not raise


def test_is_plausible_rejects_too_few_options() -> None:
    text = "Options:\n" + "\n".join(f"-x{i}        desc {i}" for i in range(5)) + "\n"
    assert is_plausible(parse(text)) is False


def test_is_plausible_rejects_missing_sanity_flags() -> None:
    text = "Options:\n" + "\n".join(f"-x{i}        desc {i}" for i in range(25)) + "\n"
    options = parse(text)
    assert len(options) >= 20
    assert is_plausible(options) is False


def _make_fake_uxplay(path: Path, help_text: str) -> str:
    script = path / "fake-uxplay.sh"
    script.write_text(f"#!/bin/sh\ncat <<'EOF'\n{help_text}\nEOF\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_run_and_parse_caches_and_a_binary_content_change_busts_it(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(_cache, "cache_dir", lambda: tmp_path / "cache")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = _make_fake_uxplay(bin_dir, FIXTURE_1_73_6)

    first = run_and_parse(fake)
    assert is_plausible(first)

    # Rewrite the script with different (still plausible) content but keep
    # the exact same size -- a size-only cache key would wrongly hit here,
    # but mtime advances so this must still bust the cache.
    import time

    time.sleep(0.01)
    other_text = FIXTURE_1_73_6.replace("-nh ", "-NH ")
    fake_path = Path(fake)
    fake_path.write_text(f"#!/bin/sh\ncat <<'EOF'\n{other_text}\nEOF\n")
    fake_path.chmod(fake_path.stat().st_mode | stat.S_IEXEC)

    second = run_and_parse(fake)
    by_flag = {o.flag: o for o in second}
    assert "NH" in by_flag  # picked up the rewritten script, not the cache


def test_run_and_parse_recovers_from_a_corrupt_cache_file(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(_cache, "cache_dir", lambda: tmp_path / "cache")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = _make_fake_uxplay(bin_dir, FIXTURE_1_73_6)

    import os

    st = os.stat(fake)
    cache_path = tmp_path / "cache" / f"helpdoc-{st.st_mtime_ns}-{st.st_size}.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text("{not valid json at all")

    options = run_and_parse(fake)
    assert is_plausible(options)


def test_run_and_parse_missing_binary_returns_empty_list() -> None:
    assert run_and_parse("/no/such/binary/anywhere") == []


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("uxplay") is None, reason="uxplay binary not installed")
def test_run_and_parse_against_the_real_binary() -> None:
    options = run_and_parse(shutil.which("uxplay"))
    assert is_plausible(options)
