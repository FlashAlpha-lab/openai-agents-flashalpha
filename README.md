# openai-agents-flashalpha

[![PyPI](https://img.shields.io/pypi/v/openai-agents-flashalpha)](https://pypi.org/project/openai-agents-flashalpha/)
[![CI](https://github.com/FlashAlpha-lab/openai-agents-flashalpha/actions/workflows/ci.yml/badge.svg)](https://github.com/FlashAlpha-lab/openai-agents-flashalpha/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/FlashAlpha-lab/openai-agents-flashalpha/blob/main/LICENSE)

OpenAI Agents SDK tools for options analytics: gamma exposure (GEX), dealer positioning key levels, Black-Scholes Greeks, implied volatility, plus max pain and the full exposure summary on paid plans. They come from the [FlashAlpha](https://flashalpha.com) options analytics API, which computes them on demand: the positioning analytics from the options chain (live on paid plans, delayed on a Free key), the Greeks and implied volatility from the inputs you pass. The tools are typed `agents.FunctionTool` objects, ready for `Agent(tools=...)`, and the first example below runs on a Free key.

The OpenAI Agents SDK ships no finance tools. This package adds read-only options data tools (call wall, put wall, gamma flip, GEX by strike, options Greeks, an IV solver) built on the official [`flashalpha`](https://pypi.org/project/flashalpha/) Python SDK. API documentation: [flashalpha.com/docs](https://flashalpha.com/docs).

## Install

```bash
pip install openai-agents-flashalpha
```

Version 0.1.2 is the first release on PyPI (0.1.0 and 0.1.1 never reached it). It needs Python 3.10 or later and installs the OpenAI Agents SDK (`openai-agents`) and the `flashalpha` SDK with it.

Get an API key at [flashalpha.com](https://flashalpha.com) and set it in the environment:

```bash
export FLASHALPHA_API_KEY="YOUR_API_KEY"
```

You can also pass it: `FlashAlphaTools(api_key="YOUR_API_KEY")` or `flashalpha_tools(api_key="YOUR_API_KEY")`.

## Quickstart (Free key)

Key levels from options dealer positioning on AAPL, one request:

```python
from openai_agents_flashalpha import FlashAlphaTools

print(FlashAlphaTools().key_levels("AAPL"))
```

Sample data, trimmed: synthetic values, not market data. Your key returns the same shape.

```text
{'symbol': 'AAPL', 'underlying_price': 100.0, 'as_of': '2030-01-02T15:00:00Z',
 'levels': {'gamma_flip': 98.5, 'gamma_flip_status': 'available',
            'max_positive_gamma': 105.0, 'max_negative_gamma': 95.0,
            'call_wall': 110.0, 'put_wall': 90.0, 'highest_oi_strike': 100.0,
            'zero_dte_magnet': None}}
```

Use `gamma_flip` as a certified level only when `gamma_flip_status` is `"available"`. A numeric `gamma_flip` with any other status, or with no status, is an unverified level, and a null `gamma_flip` means no supportable level was found.

A Free key covers single stocks such as AAPL; a stock outside the Free list gets a `403` with a `try_instead` suggestion. ETFs such as SPY and QQQ, and indexes, need the Basic plan. CME futures (`ES=F` and other `=F` symbols) need Growth.

## Tracing and your API key

The OpenAI Agents SDK traces agent runs by default. When a tool fails, the SDK records the tool's error text on the trace span, and those spans are exported to OpenAI.

`FlashAlphaTools` turns every exception into key-free text inside its own client, before the Agents SDK sees it: FlashAlpha SDK errors and network errors are re-raised as `FlashAlphaToolError` with every form of the API key masked as `***`, and any other exception becomes a fixed message that names only its type. So when a FlashAlpha tool fails, the error on the span, the text the model reads and the SDK's log lines hold no FlashAlpha API key. The offline test suite checks this with an in-memory trace processor. The tool arguments the model sends (a symbol, an expiry, option inputs) are recorded on spans by default, as they are sent. The key is never one of them, so keep it out of prompts and agent instructions too.

To turn tracing off for the whole process:

```python
from agents import set_tracing_disabled

set_tracing_disabled(True)
```

`set_tracing_disabled` is part of the OpenAI Agents SDK (`openai-agents`, which this package requires). Setting the environment variable `OPENAI_AGENTS_DISABLE_TRACING=1` before the program starts does the same.

## Use the tools in an agent

`flashalpha_tools()` returns the 5 Free tools. The plan is not read from your key: pass `tier="basic"` to add max pain, or `tier="growth"` to add max pain and the exposure summary. The API key is bound inside them and is never a tool parameter, so the model never sees it. The agent itself also needs your own OpenAI key in `OPENAI_API_KEY`.

```python
from agents import Agent, Runner
from openai_agents_flashalpha import flashalpha_tools

agent = Agent(
    name="Options analyst",
    instructions="Answer with FlashAlpha options data. Explain what each number means. Give no trading advice.",
    tools=flashalpha_tools(),  # tier="basic" or tier="growth" adds the paid-plan tools
)
result = Runner.run_sync(agent, "What are the call wall, put wall and gamma flip for AAPL?")
print(result.final_output)
```

When a request needs a higher plan, the tool tells the model which plan when it is known, and the API's `try_instead` suggestion when there is one, so the agent can explain the refusal.

## Tools and plans

| Tool | Plain method | Endpoint | Plan |
|------|--------------|----------|------|
| `flashalpha_key_levels` | `key_levels(symbol)` | `GET /v1/exposure/levels/{symbol}` | Free |
| `flashalpha_option_expirations` | `option_expirations(symbol)` | `GET /v1/options/{ticker}` | Free |
| `flashalpha_gamma_exposure` | `gamma_exposure(symbol, expiration=None)` | `GET /v1/exposure/gex/{symbol}?expiration=` | Free (single stocks, one expiry per call, any expiry after today) |
| `flashalpha_bsm_greeks` | `bsm_greeks(spot, strike, dte, sigma, option_type="call")` | `GET /v1/pricing/greeks` | Free |
| `flashalpha_implied_volatility` | `implied_volatility(spot, strike, dte, price, option_type="call")` | `GET /v1/pricing/iv` | Free |
| `flashalpha_max_pain` | `max_pain(symbol, expiration=None)` | `GET /v1/maxpain/{symbol}` | Basic |
| `flashalpha_exposure_summary` | `exposure_summary(symbol)` | `GET /v1/exposure/summary/{symbol}` | Growth |

| `tier=` | Tools | Daily requests on that plan |
|---------|-------|-----------------------------|
| `"free"` (default) | the 5 Free tools | 5 |
| `"basic"` | + `flashalpha_max_pain`, and ETF and index symbols | 250 |
| `"growth"` | + `flashalpha_exposure_summary`, same-day (0DTE) GEX and key levels requests, and CME futures | 10,000 |

Subscribers from before 2026-03-20 keep same-day (0DTE) access to GEX and key levels requests on their current plan.

Plan details: [flashalpha.com/docs/tiers.md](https://flashalpha.com/docs/tiers.md).

Notes:

- `gamma_exposure` returns `net_gex` (dollars of dealer delta to hedge per 1% move in spot), `gamma_flip`, `gamma_flip_status` and the `max_strikes` strikes (default 20) with the largest absolute net GEX. With no `expiration` it picks the first expiry after today's New York date, using `flashalpha.cli.next_expiration`; that costs one extra request. A same-day (0DTE) expiry needs Growth, except for subscribers from before 2026-03-20.
- `max_pain` returns `pin_probability` as a 0-100 composite score (open interest concentration, magnet proximity, time remaining, gamma magnitude), not as odds.
- `bsm_greeks` and `implied_volatility` are pure calculations from your inputs: `dte` is days to expiration and `sigma` is a decimal (0.25 = 25%).
- `option_expirations` returns each expiry with its strike count and strike range, and `next_expiration`.

## Plain Python, without an agent

Every tool has a plain method on `FlashAlphaTools` that returns a `dict`:

```python
from openai_agents_flashalpha import FlashAlphaTools

fa = FlashAlphaTools(max_strikes=5)
gex = fa.gamma_exposure("AAPL")  # first expiry after today, 2 requests
print(gex["expiration"], gex["net_gex"], gex["gamma_flip"], gex["gamma_flip_status"])
for row in gex["strikes"]:
    print(row["strike"], row["net_gex"])

print(fa.bsm_greeks(spot=100, strike=105, dte=30, sigma=0.25)["first_order"])
```

## Errors

Failed calls raise `FlashAlphaToolError`. Its text never contains the API key. On a `403` it names the plan the request needs (`required_plan`) when the API or the method's own plan gives one and, when the API gives one, `try_instead`: the same call on a symbol your plan covers.

```python
from openai_agents_flashalpha import FlashAlphaToolError, FlashAlphaTools

try:
    FlashAlphaTools().max_pain("AAPL")  # Basic plan
except FlashAlphaToolError as err:
    print(err.status_code, err.required_plan, err)
```

Inside an agent, the tool returns that same masked text to the model instead of raising. Other unexpected errors reach the model only as a fixed message.

## Development

```bash
pip install -e ".[test]"
pytest
```

The tests run offline with a fake client and synthetic Sample data.

## Links

- FlashAlpha: [flashalpha.com](https://flashalpha.com)
- API documentation: [flashalpha.com/docs](https://flashalpha.com/docs)
- Metric definitions: [glossary](https://flashalpha.com/docs/glossary.md) and [dealer positioning methodology](https://flashalpha.com/docs/dealer-positioning.md)
- Python SDK: [flashalpha on PyPI](https://pypi.org/project/flashalpha/)

The data describes options positioning and how each number is computed. It is not investment advice.

## License

MIT. See [LICENSE](https://github.com/FlashAlpha-lab/openai-agents-flashalpha/blob/main/LICENSE).
