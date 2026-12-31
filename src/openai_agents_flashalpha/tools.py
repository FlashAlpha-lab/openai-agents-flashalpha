"""FlashAlpha options analytics as OpenAI Agents SDK function tools.

:func:`flashalpha_tools` returns ``agents.FunctionTool`` objects built with
``agents.function_tool`` over closures bound to one :class:`FlashAlphaTools`
instance. The API key stays inside that instance: it is never a tool parameter,
so the model never sees it or sends it.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from agents import FunctionTool, RunContextWrapper, function_tool

from .client import FlashAlphaTools, FlashAlphaToolError, OptionType

__all__ = ["Tier", "TOOL_NAMES", "flashalpha_tools"]

Tier = Literal["free", "basic", "growth"]

_FREE = (
    "flashalpha_key_levels",
    "flashalpha_option_expirations",
    "flashalpha_gamma_exposure",
    "flashalpha_bsm_greeks",
    "flashalpha_implied_volatility",
)
_BASIC = _FREE + ("flashalpha_max_pain",)
_GROWTH = _BASIC + ("flashalpha_exposure_summary",)

#: The tool names :func:`flashalpha_tools` returns for each plan tier, in order.
TOOL_NAMES: dict[str, tuple[str, ...]] = {"free": _FREE, "basic": _BASIC, "growth": _GROWTH}

_FALLBACK_ERROR = "An error occurred while running the tool."


def _tool_error(ctx: RunContextWrapper[Any], error: Exception) -> str:
    """Show the model the masked FlashAlpha error text, and nothing else.

    FlashAlphaToolError messages never contain the API key, and a 403 names the
    plan needed, which lets the model explain the refusal. Any other error gets
    a fixed text, as the Agents SDK does by default.
    """
    if isinstance(error, FlashAlphaToolError):
        return f"FlashAlpha error: {error}"
    return _FALLBACK_ERROR


def _build(fn: Any, name: str) -> FunctionTool:
    return function_tool(fn, name_override=name, failure_error_function=_tool_error)


def flashalpha_tools(api_key: str | None = None, tier: Tier = "free") -> list[FunctionTool]:
    """Build FlashAlpha options analytics tools for an OpenAI Agents SDK ``Agent``.

    Parameters
    ----------
    api_key : str, optional
        A FlashAlpha API key. When omitted, ``FLASHALPHA_API_KEY`` is read.
    tier : {"free", "basic", "growth"}
        The FlashAlpha plan of the key. ``"free"`` returns 5 tools (key levels,
        option expirations, gamma exposure, BSM Greeks, implied volatility),
        ``"basic"`` adds max pain and ``"growth"`` adds the exposure summary.
        The plan is not detected from the key: pass the tier you subscribe to.

    Returns
    -------
    list of agents.FunctionTool
        Tools named as in :data:`TOOL_NAMES` for the tier.

    Raises
    ------
    ValueError
        When ``tier`` is not one of the three names.
    FlashAlphaToolError
        When no key is given and ``FLASHALPHA_API_KEY`` is not set.

    Examples
    --------
    >>> from agents import Agent
    >>> from openai_agents_flashalpha import flashalpha_tools
    >>> agent = Agent(name="Options analyst", tools=flashalpha_tools())  # doctest: +SKIP
    """
    if tier not in TOOL_NAMES:
        # The given value is not echoed: a key passed as tier by mistake stays out of the text.
        raise ValueError(f"tier must be one of {sorted(TOOL_NAMES)}")
    fa = FlashAlphaTools(api_key)

    # Each SDK call is blocking HTTP: it runs in a worker thread, so the agent's
    # event loop keeps running while FlashAlpha answers.

    async def key_levels(symbol: str) -> dict[str, Any]:
        """Options dealer positioning key levels for a US stock or ETF: gamma flip, call wall, put wall, max positive and max negative gamma strikes, highest open interest strike and 0DTE magnet. Plan: Free for single stocks such as AAPL (a stock outside the Free list gets a 403 with try_instead); ETFs (SPY, QQQ) and indexes need Basic; CME futures (ES=F) need Growth. Use gamma_flip as a certified level only when gamma_flip_status is "available"; a numeric gamma_flip with any other or no status is an unverified level, and a null gamma_flip means no supportable level.

        Args:
            symbol: Underlying ticker, for example AAPL.
        """
        return await asyncio.to_thread(fa.key_levels, symbol)

    async def option_expirations(symbol: str) -> dict[str, Any]:
        """Listed option expirations for a symbol, each with its strike count and strike range, plus next_expiration (the first expiry after today in New York). Plan: Free for single stocks; ETFs and indexes need Basic; CME futures need Growth. On a Free key, flashalpha_gamma_exposure takes any listed expiry after today, such as next_expiration; a same-day expiry needs Growth, except for subscribers from before 2026-03-20.

        Args:
            symbol: Underlying ticker, for example AAPL.
        """
        return await asyncio.to_thread(fa.option_expirations, symbol)

    async def gamma_exposure(symbol: str, expiration: str | None = None) -> dict[str, Any]:
        """Gamma exposure (GEX) by strike for one option expiry: net_gex (dollars of dealer delta to hedge per 1% move in spot), gamma_flip, gamma_flip_status and the strikes with the largest absolute net GEX. Plan: Free for single stocks, one expiry per call, any listed expiry after today; ETFs and indexes need Basic; CME futures need Growth; a same-day (0DTE) expiry needs Growth, except for subscribers from before 2026-03-20. Use gamma_flip as a certified level only when gamma_flip_status is "available"; a numeric gamma_flip with any other or no status is an unverified level, and a null gamma_flip means no supportable level.

        Args:
            symbol: Underlying ticker, for example AAPL.
            expiration: Expiry date as yyyy-MM-dd. Leave null to use the first expiry after today.
        """
        return await asyncio.to_thread(fa.gamma_exposure, symbol, expiration)

    async def bsm_greeks(
        spot: float, strike: float, dte: float, sigma: float, option_type: OptionType = "call"
    ) -> dict[str, Any]:
        """Black-Scholes-Merton theoretical price and Greeks for one option: delta, gamma, theta (per day), vega (per 1 vol point), rho, vanna, charm, vomma, speed, zomma, color and ultima. A pure calculation from the inputs, with no market data. Plan: Free.

        Args:
            spot: Underlying price.
            strike: Strike price.
            dte: Days to expiration.
            sigma: Annualized implied volatility as a decimal, for example 0.25 for 25%.
            option_type: "call" or "put".
        """
        return await asyncio.to_thread(fa.bsm_greeks, spot, strike, dte, sigma, option_type)

    async def implied_volatility(
        spot: float, strike: float, dte: float, price: float, option_type: OptionType = "call"
    ) -> dict[str, Any]:
        """Implied volatility solved from an option price (Black-Scholes-Merton), as a decimal and in percent. Plan: Free. The API refuses a price outside the arbitrage-free range.

        Args:
            spot: Underlying price.
            strike: Strike price.
            dte: Days to expiration.
            price: Option price (mid) per share.
            option_type: "call" or "put".
        """
        return await asyncio.to_thread(
            fa.implied_volatility, spot, strike, dte, price, option_type
        )

    async def max_pain(symbol: str, expiration: str | None = None) -> dict[str, Any]:
        """Max pain analysis: the strike where the total intrinsic value paid to option holders is lowest, the distance from spot, the pain curve, open interest by strike, dealer alignment (gamma flip, call wall, put wall) and pin_probability, a 0-100 composite score from open interest concentration, magnet proximity, time remaining and gamma magnitude (a score, not percentage odds). Plan: Basic; CME futures need Growth. In dealer_alignment, use gamma_flip as a certified level only when gamma_flip_status is "available"; when the response gives no status, a numeric gamma_flip is an unverified level.

        Args:
            symbol: Underlying ticker, for example AAPL or SPY.
            expiration: Expiry date as yyyy-MM-dd. Leave null for the full chain.
        """
        return await asyncio.to_thread(fa.max_pain, symbol, expiration)

    async def exposure_summary(symbol: str) -> dict[str, Any]:
        """Full options exposure summary: net GEX, DEX, VEX and CHEX, gamma flip, gamma regime, dealer hedging estimates for a 1% move in spot and the 0DTE share of GEX. Plan: Growth. Use gamma_flip as a certified level only when gamma_flip_status is "available"; a numeric gamma_flip with any other status is an unverified level and the regime is then "unknown".

        Args:
            symbol: Underlying ticker, for example AAPL or SPY.
        """
        return await asyncio.to_thread(fa.exposure_summary, symbol)

    functions = {
        "flashalpha_key_levels": key_levels,
        "flashalpha_option_expirations": option_expirations,
        "flashalpha_gamma_exposure": gamma_exposure,
        "flashalpha_bsm_greeks": bsm_greeks,
        "flashalpha_implied_volatility": implied_volatility,
        "flashalpha_max_pain": max_pain,
        "flashalpha_exposure_summary": exposure_summary,
    }
    return [_build(functions[name], name) for name in TOOL_NAMES[tier]]
