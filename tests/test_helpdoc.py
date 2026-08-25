"""Tests for uxplay_gui.helpdoc.

The fixture is real captured `uxplay -h` output (not hand-transcribed) from
the installed 1.73.6 binary, per SPEC.md S:8.2's stated preference.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from uxplay_gui.helpdoc import Arity, is_plausible, merge_arity, parse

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
