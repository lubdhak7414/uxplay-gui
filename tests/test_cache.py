from __future__ import annotations

from pathlib import Path

from uxplay_gui import _cache


def test_write_then_read_roundtrips(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "entry.json"
    _cache.write(path, {"a": 1, "b": [1, 2, 3]})
    assert _cache.read(path) == {"a": 1, "b": [1, 2, 3]}


def test_read_missing_file_is_a_miss(tmp_path: Path) -> None:
    assert _cache.read(tmp_path / "nope.json") is None


def test_read_corrupt_json_is_a_miss_not_an_error(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.json"
    path.write_text("{not valid json")
    assert _cache.read(path) is None


def test_write_never_raises_on_unwritable_directory() -> None:
    # A path under a file (not a directory) can never be created.
    bogus = Path("/dev/null/impossible/entry.json")
    _cache.write(bogus, {"x": 1})  # must not raise
