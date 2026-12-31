"""OpenAI Agents SDK tools for options analytics from the FlashAlpha API.

Gamma exposure (GEX), dealer positioning key levels (call wall, put wall, gamma
flip), Black-Scholes Greeks, implied volatility, max pain and the exposure
summary, as plain methods (:class:`FlashAlphaTools`) and as Agents SDK function
tools (:func:`flashalpha_tools`). Docs: https://flashalpha.com/docs
"""

from .client import PLAN_BY_METHOD, FlashAlphaToolError, FlashAlphaTools, OptionType
from .tools import TOOL_NAMES, Tier, flashalpha_tools

__version__ = "0.1.1"

__all__ = [
    "FlashAlphaTools",
    "FlashAlphaToolError",
    "OptionType",
    "PLAN_BY_METHOD",
    "TOOL_NAMES",
    "Tier",
    "flashalpha_tools",
    "__version__",
]
