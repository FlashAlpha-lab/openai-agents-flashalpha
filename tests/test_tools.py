"""flashalpha_tools: Agents SDK function tools, offline. All data is synthetic Sample data."""

from __future__ import annotations

import asyncio
import inspect
import json

import pytest
from agents import FunctionTool
from agents.tool_context import ToolContext
from flashalpha import AuthenticationError, TierRestrictedError

import openai_agents_flashalpha
from openai_agents_flashalpha import TOOL_NAMES, FlashAlphaToolError, flashalpha_tools

from .fakes import TEST_KEY, ny_date

FREE = [
    "flashalpha_key_levels",
    "flashalpha_option_expirations",
    "flashalpha_gamma_exposure",
    "flashalpha_bsm_greeks",
    "flashalpha_implied_volatility",
]

EXPECTED_FIELDS = {
    "flashalpha_key_levels": {"symbol"},
    "flashalpha_option_expirations": {"symbol"},
    "flashalpha_gamma_exposure": {"symbol", "expiration"},
    "flashalpha_bsm_greeks": {"spot", "strike", "dte", "sigma", "option_type"},
    "flashalpha_implied_volatility": {"spot", "strike", "dte", "price", "option_type"},
    "flashalpha_max_pain": {"symbol", "expiration"},
    "flashalpha_exposure_summary": {"symbol"},
}

PLAN_IN_DESCRIPTION = {
    "flashalpha_key_levels": "Plan: Free",
    "flashalpha_option_expirations": "Plan: Free",
    "flashalpha_gamma_exposure": "Plan: Free",
    "flashalpha_bsm_greeks": "Plan: Free",
    "flashalpha_implied_volatility": "Plan: Free",
    "flashalpha_max_pain": "Plan: Basic",
    "flashalpha_exposure_summary": "Plan: Growth",
}


def _invoke(tool: FunctionTool, args: dict) -> object:
    payload = json.dumps(args)
    # ToolContext gained tool_name and tool_arguments over Agents SDK releases:
    # pass only the ones the installed version accepts.
    wanted = {"context": None, "tool_name": tool.name, "tool_call_id": "call_1", "tool_arguments": payload}
    accepted = inspect.signature(ToolContext).parameters
    ctx = ToolContext(**{k: v for k, v in wanted.items() if k in accepted})
    return asyncio.run(tool.on_invoke_tool(ctx, payload))


@pytest.mark.parametrize(
    "tier, names",
    [
        ("free", FREE),
        ("basic", FREE + ["flashalpha_max_pain"]),
        ("growth", FREE + ["flashalpha_max_pain", "flashalpha_exposure_summary"]),
    ],
)
def test_tool_names_per_tier(fake, tier, names):
    tools = flashalpha_tools(TEST_KEY, tier=tier)
    assert [t.name for t in tools] == names
    assert list(TOOL_NAMES[tier]) == names
    assert all(isinstance(t, FunctionTool) for t in tools)


def test_default_tier_is_free_with_five_tools(fake, monkeypatch):
    monkeypatch.setenv("FLASHALPHA_API_KEY", TEST_KEY)
    tools = flashalpha_tools()
    assert len(tools) == 5
    assert [t.name for t in tools] == FREE


def test_one_client_shared_by_all_tools(fake):
    flashalpha_tools(TEST_KEY, tier="growth")
    assert len(fake.instances) == 1


@pytest.mark.parametrize("tier", ["free", "basic", "growth"])
def test_schemas_have_fields_and_no_api_key(fake, tier):
    for tool in flashalpha_tools(TEST_KEY, tier=tier):
        schema = tool.params_json_schema
        props = set(schema["properties"])
        assert props == EXPECTED_FIELDS[tool.name], tool.name
        dumped = json.dumps(schema).lower()
        assert "api_key" not in dumped and "apikey" not in dumped
        assert TEST_KEY not in json.dumps(schema)
        assert schema.get("additionalProperties") is False


def test_option_type_is_call_or_put(fake):
    tools = {t.name: t for t in flashalpha_tools(TEST_KEY)}
    for name in ("flashalpha_bsm_greeks", "flashalpha_implied_volatility"):
        prop = tools[name].params_json_schema["properties"]["option_type"]
        assert prop["enum"] == ["call", "put"]


def test_descriptions_name_plan_and_flip_rule(fake):
    for tool in flashalpha_tools(TEST_KEY, tier="growth"):
        assert PLAN_IN_DESCRIPTION[tool.name] in tool.description, tool.name
        assert TEST_KEY not in tool.description
    flip_tools = {"flashalpha_key_levels", "flashalpha_gamma_exposure", "flashalpha_max_pain",
                  "flashalpha_exposure_summary"}
    for tool in flashalpha_tools(TEST_KEY, tier="growth"):
        if tool.name in flip_tools:
            assert 'gamma_flip_status is "available"' in tool.description, tool.name


def test_invalid_tier(fake):
    with pytest.raises(ValueError, match="tier"):
        flashalpha_tools(TEST_KEY, tier="alpha")  # type: ignore[arg-type]


def test_invalid_tier_does_not_echo_a_key_passed_as_tier(fake):
    # Arguments swapped by mistake: the key lands in tier and must not reach the text.
    with pytest.raises(ValueError) as info:
        flashalpha_tools("free", TEST_KEY)  # type: ignore[arg-type]
    assert TEST_KEY not in str(info.value) and TEST_KEY not in repr(info.value)


def test_missing_key(fake):
    with pytest.raises(FlashAlphaToolError):
        flashalpha_tools()


def test_invoke_key_levels(fake):
    tool = flashalpha_tools(TEST_KEY)[0]
    out = _invoke(tool, {"symbol": "AAPL"})
    assert out["symbol"] == "AAPL"
    assert out["levels"]["call_wall"] == 110.0
    assert fake.instances[-1].calls == [("exposure_levels", ("AAPL",), {})]


def test_invoke_gamma_exposure_null_expiry_uses_next(fake):
    tool = {t.name: t for t in flashalpha_tools(TEST_KEY)}["flashalpha_gamma_exposure"]
    out = _invoke(tool, {"symbol": "AAPL", "expiration": None})
    assert out["expiration"] == ny_date(3)
    assert len(out["strikes"]) == 20


def test_invoke_greeks_and_iv(fake):
    tools = {t.name: t for t in flashalpha_tools(TEST_KEY)}
    greeks = _invoke(
        tools["flashalpha_bsm_greeks"],
        {"spot": 101, "strike": 105, "dte": 30, "sigma": 0.2, "option_type": "put"},
    )
    assert greeks["theoretical_price"] == 2.5
    iv = _invoke(
        tools["flashalpha_implied_volatility"],
        {"spot": 99, "strike": 95, "dte": 14, "price": 2.5, "option_type": "call"},
    )
    assert iv["implied_volatility_pct"] == 20.0
    # Each input reaches the SDK under its own name, none swapped or dropped.
    calls = [c for inst in fake.instances for c in inst.calls]
    assert ("greeks", (), {"spot": 101, "strike": 105, "dte": 30, "sigma": 0.2, "type": "put"}) in calls
    assert ("iv", (), {"spot": 99, "strike": 95, "dte": 14, "price": 2.5, "type": "call"}) in calls


def test_tool_error_reaches_model_masked(fake):
    fake.errors["exposure_levels"] = AuthenticationError(f"bad key {TEST_KEY}", status_code=401)
    tool = flashalpha_tools(TEST_KEY)[0]
    out = _invoke(tool, {"symbol": "AAPL"})
    assert isinstance(out, str)
    assert out.startswith("FlashAlpha error:")
    assert "401" in out
    assert TEST_KEY not in out


def test_tool_403_tells_model_the_plan(fake):
    fake.errors["max_pain"] = TierRestrictedError(
        "Requires Basic plan or higher", status_code=403, response={"required_plan": "basic"},
        required_plan="basic",
    )
    tool = {t.name: t for t in flashalpha_tools(TEST_KEY, tier="basic")}["flashalpha_max_pain"]
    out = _invoke(tool, {"symbol": "AAPL", "expiration": None})
    assert "Required plan: basic" in out


def test_unexpected_error_text_hidden_from_model(fake):
    # The SDK error's own text (which the Agents SDK would also put on the trace
    # span) never leaves the client: the tool sees a fixed FlashAlphaToolError.
    fake.errors["exposure_levels"] = RuntimeError(f"internal detail {TEST_KEY}")
    tool = flashalpha_tools(TEST_KEY)[0]
    out = _invoke(tool, {"symbol": "AAPL"})
    assert out == "FlashAlpha error: FlashAlpha key_levels failed unexpectedly (RuntimeError)"
    assert TEST_KEY not in out and "internal detail" not in out


def test_tool_functions_are_async(fake):
    # The blocking SDK call runs in a worker thread, off the agent's event loop.
    import threading

    seen = []
    original = fake.exposure_levels

    def record_thread(self, symbol):
        seen.append(threading.current_thread() is threading.main_thread())
        return original(self, symbol)

    fake.exposure_levels = record_thread
    try:
        out = _invoke(flashalpha_tools(TEST_KEY)[0], {"symbol": "AAPL"})
    finally:
        fake.exposure_levels = original
    assert out["symbol"] == "AAPL"
    assert seen == [False]


def test_public_interface():
    assert openai_agents_flashalpha.__version__ == "0.1.2"
    # The supported public names: removing one from both the module and __all__ must fail here.
    supported = {"FlashAlphaTools", "FlashAlphaToolError", "OptionType", "PLAN_BY_METHOD",
                 "TOOL_NAMES", "Tier", "flashalpha_tools"}
    assert supported <= set(openai_agents_flashalpha.__all__)
    for name in supported | set(openai_agents_flashalpha.__all__):
        assert hasattr(openai_agents_flashalpha, name)
