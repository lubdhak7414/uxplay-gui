from __future__ import annotations

from uxplay_gui import advanced_groups


def test_group_for_known_flags() -> None:
    assert advanced_groups.group_for("fs") == "Video"
    assert advanced_groups.group_for("al") == "Audio"
    assert advanced_groups.group_for("p") == "Network and clients"
    assert advanced_groups.group_for("mp4") == "Recording and diagnostics"


def test_group_for_unknown_flag_is_uncategorized() -> None:
    assert advanced_groups.group_for("totally-unknown-flag") == advanced_groups.UNCATEGORIZED


def test_excluded_flags() -> None:
    assert "h" in advanced_groups.EXCLUDED_FLAGS
    assert "v" in advanced_groups.EXCLUDED_FLAGS
    assert "rc" in advanced_groups.EXCLUDED_FLAGS
