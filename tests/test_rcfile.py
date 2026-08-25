"""Tests for uxplay_gui.rcfile — the highest-value unit in the project.

A wrong quote is either loud (a fatal "unknown option") or silent (a
truncated value the user never notices). These tests exist to make both
impossible before any Qt code is written.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from uxplay_gui.rcfile import (
    _NON_ASCII_WHITESPACE,
    Option,
    UnrepresentableValue,
    format_item,
    render,
    write,
)


def _read_value(flag: str, value: str) -> str:
    """Parse the single token UxPlay's own tokenizer would produce.

    Mirrors read_config_file (uxplay.cpp:2787): split on the literal byte
    ' ', quoted items run to the matching (unescaped) quote, a backslash
    never removes itself.
    """
    line = format_item(flag, value, required=False)
    assert line is not None
    rest = line[len(flag):]
    if rest == "":
        return ""
    assert rest.startswith(" ")
    token = rest[1:]
    if token and token[0] in "'\"":
        quote = token[0]
        body = token[1:]
        i = 0
        out = []
        while i < len(body):
            ch = body[i]
            if ch == quote:
                closes = (i + 1 >= len(body)) or body[i + 1] == " "
                escaped = i > 0 and body[i - 1] == "\\"
                if closes and not escaped:
                    return "".join(out)
            out.append(ch)
            i += 1
        return "".join(out)
    return token.split(" ", 1)[0]


# printable text, excluding characters that make a value unrepresentable or
# that this strategy cannot round-trip through the fake tokenizer above:
# tabs, non-ASCII whitespace, both quote characters present, and a value
# needing quotes that ends in a backslash (which would swallow the closing
# quote UxPlay's parser never removes).
def _representable(v: str) -> bool:
    if any(ch in _NON_ASCII_WHITESPACE for ch in v):
        return False
    if '"' in v and "'" in v:
        return False
    needs_quoting = " " in v or '"' in v or "'" in v
    return not (needs_quoting and v.endswith("\\"))


_safe_text = st.text(
    alphabet=st.characters(
        blacklist_categories=("Cc", "Cs"), blacklist_characters="\t"
    ),
    max_size=40,
).filter(_representable)


@given(_safe_text)
def test_roundtrip_property(value: str) -> None:
    line = format_item("x", value, required=False)
    assert line is not None
    assert _read_value("x", value) == value


@pytest.mark.parametrize(
    "value",
    [
        "My Living Room TV",
        "config-interval=1 ! udpsink host=127.0.0.1 port=5000",
        'He said "hi"',
        "it's fine",
        "trailing space ",
        "#hash",
        "",
    ],
)
def test_roundtrip_explicit(value: str) -> None:
    assert _read_value("x", value) == value


def test_unrepresentable_both_quotes() -> None:
    with pytest.raises(UnrepresentableValue):
        format_item("x", "he said \"it's fine\"", required=False)


def test_unrepresentable_trailing_backslash_needing_quotes() -> None:
    # Found by the round-trip property test: quoting '"\\' as '"\'' leaves
    # a backslash directly before the closing quote. UxPlay's parser only
    # honours a closing quote when the preceding character isn't a
    # backslash, and it never strips backslashes, so the added closing
    # quote itself gets swallowed into the value instead of terminating it.
    with pytest.raises(UnrepresentableValue):
        format_item("x", 'a value with a space and trailing\\', required=False)
    with pytest.raises(UnrepresentableValue):
        format_item("x", '"\\', required=False)


def test_trailing_backslash_without_quoting_need_is_fine() -> None:
    # No space or quote in the value, so it is emitted unquoted and the
    # backslash is just an ordinary trailing character.
    assert format_item("x", "no-spaces-trailing\\", required=False) == "x no-spaces-trailing\\"


def test_tab_rejected() -> None:
    with pytest.raises(UnrepresentableValue):
        format_item("x", "a\tb", required=False)


@pytest.mark.parametrize("cp", sorted(ord(c) for c in _NON_ASCII_WHITESPACE))
def test_non_ascii_whitespace_rejected(cp: int) -> None:
    with pytest.raises(UnrepresentableValue):
        format_item("x", f"a{chr(cp)}b", required=False)


def test_required_empty_omits_line() -> None:
    assert format_item("n", "", required=True) is None


def test_optional_empty_emits_bare_flag() -> None:
    assert format_item("nh", "", required=False) == "nh"


@given(_safe_text)
def test_emitted_lines_never_start_with_dash_hash_or_whitespace(
    value: str,
) -> None:
    line = format_item("x", value, required=False)
    assert line is not None
    assert not line.startswith("-")
    assert not line.startswith("#")
    assert not line[0].isspace() if line else True


@given(_safe_text)
def test_emitted_lines_never_contain_a_tab(value: str) -> None:
    line = format_item("x", value, required=False)
    assert line is not None
    assert "\t" not in line


def test_render_includes_header_and_omits_required_empty() -> None:
    text = render(
        [
            Option("n", "Living Room", required=True),
            Option("nh", "", required=True),  # required, empty -> omitted
            Option("fs", "", required=False),  # optional, empty -> bare flag
        ]
    )
    lines = text.splitlines()
    assert lines[0].startswith("#")
    assert 'n "Living Room"' in lines
    assert "fs" in lines
    assert not any(line.startswith("nh") for line in lines)


def test_render_appends_raw_lines_verbatim() -> None:
    text = render([Option("n", "x", required=True)], raw_lines=["vs 0"])
    assert "vs 0" in text.splitlines()


def test_write_is_atomic_and_readable(tmp_path: Path) -> None:
    path = tmp_path / "uxplayrc"
    write(str(path), [Option("n", "My Living Room TV", required=True)])
    text = path.read_text()
    assert 'n "My Living Room TV"' in text
    assert text.startswith("#")


UXPLAY_BIN = shutil.which("uxplay")


@pytest.mark.integration
@pytest.mark.skipif(UXPLAY_BIN is None, reason="uxplay binary not installed")
@pytest.mark.parametrize(
    "value",
    [
        "My Living Room TV",
        "it's fine",
        'He said "hi"',
    ],
)
def test_golden_against_real_parser(tmp_path: Path, value: str) -> None:
    """The only test that can catch a change in upstream's rc-file parser."""
    rc_path = tmp_path / "rc.txt"
    write(str(rc_path), [Option("n", value, required=True)])
    proc = subprocess.Popen(
        [UXPLAY_BIN, "-rc", str(rc_path), "-vs", "0", "-as", "0", "-d"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.terminate()
        out, _ = proc.communicate(timeout=3)
    assert "unknown option" not in out
    assert "had no argument" not in out
