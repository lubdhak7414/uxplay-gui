"""Derive the rc-file `Option` list from the parsed help table and the
current `OptionModel` state (PLAN.md's "one flag, one owner").

Pure transform: same `options` + same `model.as_dict()` state => same
output, in `options`' own order. No Qt import needed.
"""

from __future__ import annotations

from uxplay_gui import advanced_groups
from uxplay_gui.helpdoc import Arity, OptionSpec
from uxplay_gui.option_model import OptionModel
from uxplay_gui.rcfile import Option

# -p is presence-gated on the Simple page (fixed-port checkbox) even though
# `-p n` alone parses as REQUIRED once specified (see option_model.bind_optional).
_PRESENCE_GATED_OVERRIDE = frozenset({"p"})


def build_advanced_options(
    options: list[OptionSpec],
    model: OptionModel,
    *,
    exclude: frozenset[str] = advanced_groups.EXCLUDED_FLAGS,
) -> list[Option]:
    result: list[Option] = []
    for spec in options:
        flag = spec.flag
        if flag in exclude:
            continue
        if spec.arity is Arity.NONE:
            if model.get(flag) == "1":
                result.append(Option(flag, "", required=False))
        elif spec.arity is Arity.OPTIONAL or flag in _PRESENCE_GATED_OVERRIDE:
            if model.get(f"{flag}?") == "1":
                result.append(Option(flag, model.get(flag), required=False))
        else:
            result.append(Option(flag, model.get(flag), required=True))
    return result


def import_into_model(
    values: dict[str, str], options: list[OptionSpec], model: OptionModel
) -> None:
    """One-shot import (SPEC.md S:9.4): translate a flag->argument dict, as
    produced by `rcfile.read()` from a user's pre-existing rc file, into
    `OptionModel` state — reconstructing the presence convention each
    widget expects from the flag's arity, since `rcfile.read()` only knows
    about arguments, not presence. A flag not in `options` (arity unknown)
    is treated as REQUIRED, the safest default: its value is set directly
    with no synthetic presence key."""
    arity_by_flag = {spec.flag: spec.arity for spec in options}
    for flag, value in values.items():
        arity = arity_by_flag.get(flag, Arity.REQUIRED)
        if arity is Arity.NONE:
            model.set(flag, "1")
        elif arity is Arity.OPTIONAL or flag in _PRESENCE_GATED_OVERRIDE:
            model.set(f"{flag}?", "1")
            model.set(flag, value)
        else:
            model.set(flag, value)


# Used only in degraded mode (SPEC.md S:9.1), when `helpdoc.run_and_parse`
# returned [] and there is no real OptionSpec table to drive Advanced-page
# generation from. The Simple page still needs *some* arity classification
# for its seven hardcoded flags so `build_advanced_options` can still emit
# them correctly (mp4 is OPTIONAL, same as its real help arity).
SIMPLE_FALLBACK_SPECS = [
    OptionSpec("n", "", Arity.REQUIRED),
    OptionSpec("nh", "", Arity.NONE),
    OptionSpec("pin", "", Arity.OPTIONAL),
    OptionSpec("vs", "", Arity.REQUIRED),
    OptionSpec("as", "", Arity.REQUIRED),
    OptionSpec("p", "", Arity.REQUIRED),
    OptionSpec("mp4", "", Arity.OPTIONAL),
]
