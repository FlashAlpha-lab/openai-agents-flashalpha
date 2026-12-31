"""Tool errors stay key-free on Agents SDK trace spans, offline. All data is synthetic Sample data.

The OpenAI Agents SDK records ``str(error)`` of a failed tool on its trace span
when the tool has its own failure_error_function, and the default trace
processor exports spans to OpenAI. These tests register an in-memory trace
processor instead (nothing is exported) and check that no recorded span error,
returned text or log line holds the FlashAlpha API key.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from typing import Any

import pytest
from agents import set_trace_processors, set_tracing_disabled
from agents.tool_context import ToolContext
from agents.tracing import TracingProcessor, function_span, trace
from flashalpha import AuthenticationError, FlashAlphaError, TierRestrictedError

from openai_agents_flashalpha import flashalpha_tools

from .fakes import TEST_KEY


class RecordingProcessor(TracingProcessor):
    """Keeps every finished trace and span in memory."""

    def __init__(self) -> None:
        self.traces: list[Any] = []
        self.spans: list[Any] = []

    def on_trace_start(self, trace: Any) -> None:
        pass

    def on_trace_end(self, trace: Any) -> None:
        self.traces.append(trace)

    def on_span_start(self, span: Any) -> None:
        pass

    def on_span_end(self, span: Any) -> None:
        self.spans.append(span)

    def shutdown(self) -> None:
        pass

    def force_flush(self) -> None:
        pass


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch):
    """Replace the trace processors (and so the OpenAI exporter) with a recorder."""
    import agents.tracing as tracing

    monkeypatch.delenv("OPENAI_AGENTS_DISABLE_TRACING", raising=False)
    get_processors = getattr(tracing, "get_trace_processors", None)
    previous = list(get_processors()) if get_processors else []
    rec = RecordingProcessor()
    set_trace_processors([rec])
    set_tracing_disabled(False)
    try:
        yield rec
    finally:
        set_trace_processors(previous)


def _context(tool: Any, payload: str) -> ToolContext:
    wanted = {"context": None, "tool_name": tool.name, "tool_call_id": "call_1", "tool_arguments": payload}
    accepted = inspect.signature(ToolContext).parameters
    return ToolContext(**{k: v for k, v in wanted.items() if k in accepted})


def _invoke_traced(tool: Any, args: dict) -> Any:
    """Call ``tool.on_invoke_tool`` inside a trace and a function span, as a run does."""
    payload = json.dumps(args)

    async def run() -> Any:
        with trace("flashalpha tracing test"):
            with function_span(tool.name, input=payload):
                return await tool.on_invoke_tool(_context(tool, payload), payload)

    return asyncio.run(run())


def _span_errors(rec: RecordingProcessor) -> list[dict]:
    return [span.error for span in rec.spans if getattr(span, "error", None)]


def _key_level_tool() -> Any:
    tools = {t.name: t for t in flashalpha_tools(TEST_KEY)}
    return tools["flashalpha_key_levels"]


@pytest.mark.parametrize(
    "error",
    [
        FlashAlphaError(f"Request failed for key {TEST_KEY}", status_code=500),
        AuthenticationError(f"Invalid API key: {TEST_KEY}", status_code=401),
        TierRestrictedError(
            f"key {TEST_KEY} is on the free plan", status_code=403,
            response={"required_plan": "basic", "try_instead": f"/v1/x?apiKey={TEST_KEY}"},
            required_plan="basic",
        ),
    ],
    ids=["generic", "401", "403"],
)
def test_span_error_and_tool_text_hold_no_key(fake, recorder, caplog, error):
    fake.errors["exposure_levels"] = error
    tool = _key_level_tool()
    with caplog.at_level(logging.DEBUG):
        out = _invoke_traced(tool, {"symbol": "AAPL"})

    # The model sees masked text, not an exception.
    assert isinstance(out, str)
    assert out.startswith("FlashAlpha error:")
    assert TEST_KEY not in out
    assert "***" in out

    # The SDK recorded the tool error on the function span, without the key.
    errors = _span_errors(recorder)
    assert errors, "the Agents SDK recorded no span error"
    for span_error in errors:
        assert TEST_KEY not in json.dumps(span_error)
    assert any(e.get("data", {}).get("tool_name") == "flashalpha_key_levels" for e in errors)
    # The error text itself was recorded (masked), not withheld by the SDK.
    assert any("***" in json.dumps(e) for e in errors)

    # Nothing in any exported span or trace, nor in the SDK's log lines, holds the key.
    for item in recorder.spans + recorder.traces:
        assert TEST_KEY not in json.dumps(item.export(), default=str)
    assert TEST_KEY not in caplog.text


def test_unexpected_error_on_span_is_fixed_text(fake, recorder):
    fake.errors["exposure_levels"] = RuntimeError(f"internal detail {TEST_KEY}")
    out = _invoke_traced(_key_level_tool(), {"symbol": "AAPL"})
    assert out == "FlashAlpha error: FlashAlpha key_levels failed unexpectedly (RuntimeError)"
    errors = _span_errors(recorder)
    assert errors
    dumped = json.dumps(errors)
    assert TEST_KEY not in dumped and "internal detail" not in dumped


def test_malformed_response_on_span_is_fixed_text(fake, recorder, monkeypatch):
    # Shaping a malformed response also fails inside FlashAlphaTools, as fixed text.
    monkeypatch.setattr(fake, "gex", lambda self, symbol, **kw: None)
    tool = {t.name: t for t in flashalpha_tools(TEST_KEY)}["flashalpha_gamma_exposure"]
    out = _invoke_traced(tool, {"symbol": "AAPL", "expiration": "2030-01-18"})
    assert out == "FlashAlpha error: FlashAlpha gamma_exposure failed unexpectedly (AttributeError)"
    dumped = json.dumps(_span_errors(recorder))
    assert "failed unexpectedly (AttributeError)" in dumped
    assert TEST_KEY not in dumped


def test_successful_call_records_no_span_error(fake, recorder):
    out = _invoke_traced(_key_level_tool(), {"symbol": "AAPL"})
    assert out["levels"]["call_wall"] == 110.0
    assert _span_errors(recorder) == []
    assert any(span.span_data.type == "function" for span in recorder.spans)


def test_set_tracing_disabled_is_importable():
    # The README tells readers to turn tracing off this way.
    import agents

    assert callable(agents.set_tracing_disabled)
    assert "disabled" in inspect.signature(agents.set_tracing_disabled).parameters
