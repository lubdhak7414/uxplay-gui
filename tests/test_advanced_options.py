from __future__ import annotations

from uxplay_gui.advanced_options import build_advanced_options
from uxplay_gui.helpdoc import Arity, OptionSpec
from uxplay_gui.option_model import OptionModel
from uxplay_gui.rcfile import Option, format_item


def spec_for(flag: str, arity: Arity = Arity.REQUIRED) -> OptionSpec:
    return OptionSpec(flag, f"desc for {flag}", arity)


def test_none_arity_present_emits_bare_option() -> None:
    model = OptionModel()
    model.set("fs", "1")
    result = build_advanced_options([spec_for("fs", Arity.NONE)], model)
    assert result == [Option("fs", "", required=False)]


def test_none_arity_absent_emits_nothing() -> None:
    model = OptionModel()
    result = build_advanced_options([spec_for("fs", Arity.NONE)], model)
    assert result == []

    model2 = OptionModel()
    model2.set("fs", "")
    result2 = build_advanced_options([spec_for("fs", Arity.NONE)], model2)
    assert result2 == []


def test_optional_checked_no_text_emits_bare_option() -> None:
    model = OptionModel()
    model.set("pin?", "1")
    result = build_advanced_options([spec_for("pin", Arity.OPTIONAL)], model)
    assert result == [Option("pin", "", required=False)]


def test_optional_checked_with_text_emits_value() -> None:
    model = OptionModel()
    model.set("pin?", "1")
    model.set("pin", "1234")
    result = build_advanced_options([spec_for("pin", Arity.OPTIONAL)], model)
    assert result == [Option("pin", "1234", required=False)]


def test_optional_unchecked_emits_nothing_even_with_text() -> None:
    model = OptionModel()
    model.set("pin", "1234")
    result = build_advanced_options([spec_for("pin", Arity.OPTIONAL)], model)
    assert result == []

    model2 = OptionModel()
    model2.set("pin?", "")
    model2.set("pin", "1234")
    result2 = build_advanced_options([spec_for("pin", Arity.OPTIONAL)], model2)
    assert result2 == []


def test_p_flag_presence_gated_override() -> None:
    model = OptionModel()
    model.set("p", "35000")
    result = build_advanced_options([spec_for("p", Arity.REQUIRED)], model)
    assert result == []

    model2 = OptionModel()
    model2.set("p?", "1")
    model2.set("p", "35000")
    result2 = build_advanced_options([spec_for("p", Arity.REQUIRED)], model2)
    assert result2 == [Option("p", "35000", required=False)]


def test_required_arity_with_value() -> None:
    model = OptionModel()
    model.set("n", "MyDevice")
    result = build_advanced_options([spec_for("n", Arity.REQUIRED)], model)
    assert result == [Option("n", "MyDevice", required=True)]


def test_required_arity_no_value_still_returned() -> None:
    model = OptionModel()
    result = build_advanced_options([spec_for("n", Arity.REQUIRED)], model)
    assert result == [Option("n", "", required=True)]
    assert format_item("n", "", True) is None


def test_enum_arity_behaves_like_required() -> None:
    model = OptionModel()
    model.set("f", "H")
    spec = OptionSpec("f", "flip", Arity.ENUM, ("H", "V", "I"))
    result = build_advanced_options([spec], model)
    assert result == [Option("f", "H", required=True)]


def test_excluded_flag_never_emitted() -> None:
    model = OptionModel()
    model.set("h", "1")
    result = build_advanced_options([spec_for("h", Arity.NONE)], model)
    assert result == []


def test_order_preservation() -> None:
    model = OptionModel()
    model.set("b", "2")
    model.set("a", "1")
    result = build_advanced_options([spec_for("b"), spec_for("a")], model)
    assert result == [Option("b", "2", required=True), Option("a", "1", required=True)]
