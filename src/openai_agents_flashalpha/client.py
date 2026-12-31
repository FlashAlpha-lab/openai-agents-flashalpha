"""Plain Python access to FlashAlpha options analytics, shaped for agent tools.

:class:`FlashAlphaTools` wraps the official ``flashalpha`` SDK. Each method makes
one API call (``gamma_exposure`` without an expiration makes two) and returns a
plain ``dict`` that an LLM can read. Errors from the SDK are re-raised as
:class:`FlashAlphaToolError`, with the API key masked.
"""

from __future__ import annotations

import json
import math
import os
import re
from typing import Any, Callable, Literal
from urllib.parse import quote, quote_plus

from flashalpha import FlashAlpha, FlashAlphaError
from flashalpha.cli import next_expiration

__all__ = ["FlashAlphaTools", "FlashAlphaToolError", "OptionType", "PLAN_BY_METHOD"]

OptionType = Literal["call", "put"]

#: The lowest FlashAlpha plan each method needs, from the API reference.
PLAN_BY_METHOD: dict[str, str] = {
    "key_levels": "Free",
    "option_expirations": "Free",
    "gamma_exposure": "Free",
    "bsm_greeks": "Free",
    "implied_volatility": "Free",
    "max_pain": "Basic",
    "exposure_summary": "Growth",
}

_ENV_KEY = "FLASHALPHA_API_KEY"
_MASK = "***"


class FlashAlphaToolError(Exception):
    """A FlashAlpha API call made by a tool failed.

    The message never contains the API key. For a ``403`` it names the plan the
    request needs, when the API or the method's own plan gives one, and, when
    the API offers one, ``try_instead``: the same call on a symbol the current
    plan covers.

    Attributes
    ----------
    status_code : int or None
        The HTTP status of the failed request, or None when no response came back.
    required_plan : str or None
        The plan the request needs (on a ``403``), or None when it is not known.
    current_plan : str or None
        The caller's plan, when the API reports it.
    try_instead : str or None
        A request the current plan covers, when the API suggests one.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        required_plan: str | None = None,
        current_plan: str | None = None,
        try_instead: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.required_plan = required_plan
        self.current_plan = current_plan
        self.try_instead = try_instead


def _lower_escapes(text: str) -> str:
    """``text`` with every ``%XX`` escape in lowercase hex (``%2B`` becomes ``%2b``)."""
    return re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), text)


def _key_forms(key: str) -> list[str]:
    """The ways ``key`` can appear in an error text, longest first.

    The literal key, its URL-encoded forms (with upper- and lowercase escapes),
    and the escaped forms ``repr`` and JSON produce, each also for the key with
    surrounding whitespace removed.
    """
    forms: set[str] = set()
    for base in {key, key.strip()}:
        if not base:
            continue
        encoded = {quote(base, safe=""), quote_plus(base, safe="")}
        forms.update(encoded)
        forms.update(_lower_escapes(form) for form in encoded)
        forms.update(
            {
                base,
                repr(base)[1:-1],
                json.dumps(base)[1:-1],
                json.dumps(base, ensure_ascii=False)[1:-1],
            }
        )
    return sorted((f for f in forms if f), key=len, reverse=True)


def _mask(text: Any, key: str | None) -> str:
    """Return ``text`` as a string with every form of ``key`` replaced by ``***``."""
    out = str(text)
    if key:
        for form in _key_forms(key):
            out = out.replace(form, _MASK)
    return out


def _header_safe(key: str) -> bool:
    """True when ``key`` can be sent as the ``X-Api-Key`` HTTP header."""
    if key[:1].isspace() or "\r" in key or "\n" in key:
        return False
    try:
        key.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return True


def _finite(value: Any) -> float:
    """``abs`` of a numeric value for sorting; non-numbers sort last."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return -1.0
    return abs(number) if math.isfinite(number) else -1.0


def _expirations_view(symbol: str, meta: dict[str, Any]) -> dict[str, Any]:
    """Shape a ``GET /v1/options/{ticker}`` response for :meth:`FlashAlphaTools.option_expirations`."""
    rows = []
    for row in meta.get("expirations") or []:
        if not isinstance(row, dict) or not row.get("expiration"):
            continue
        strikes = [s for s in row.get("strikes") or [] if isinstance(s, (int, float))]
        rows.append(
            {
                "expiration": row["expiration"],
                "strike_count": len(strikes),
                "min_strike": min(strikes) if strikes else None,
                "max_strike": max(strikes) if strikes else None,
            }
        )
    rows.sort(key=lambda r: str(r["expiration"]))
    return {
        "symbol": meta.get("symbol", symbol),
        "expirations": rows,
        "expiration_count": len(rows),
        "next_expiration": next_expiration(meta),
    }


def _gex_view(symbol: str, expiry: str, gex: dict[str, Any], max_strikes: int) -> dict[str, Any]:
    """Shape a ``GET /v1/exposure/gex/{symbol}`` response for :meth:`FlashAlphaTools.gamma_exposure`."""
    strikes = [row for row in gex.get("strikes") or [] if isinstance(row, dict)]
    top = sorted(strikes, key=lambda row: _finite(row.get("net_gex")), reverse=True)
    return {
        "symbol": gex.get("symbol", symbol),
        "expiration": expiry,
        "underlying_price": gex.get("underlying_price"),
        "as_of": gex.get("as_of"),
        "net_gex": gex.get("net_gex"),
        "net_gex_label": gex.get("net_gex_label"),
        "gamma_flip": gex.get("gamma_flip"),
        "gamma_flip_status": gex.get("gamma_flip_status"),
        "strike_count": len(strikes),
        "strikes": top[:max_strikes],
    }


class FlashAlphaTools:
    """FlashAlpha options analytics as plain methods that return dicts.

    Parameters
    ----------
    api_key : str, optional
        A FlashAlpha API key. When omitted, the ``FLASHALPHA_API_KEY``
        environment variable is read. Get a key at https://flashalpha.com.
    max_strikes : int, optional
        How many strikes :meth:`gamma_exposure` returns, the largest by
        absolute net GEX first. Default 20.

    Raises
    ------
    FlashAlphaToolError
        When no key is given and ``FLASHALPHA_API_KEY`` is not set.

    Examples
    --------
    >>> from openai_agents_flashalpha import FlashAlphaTools
    >>> tools = FlashAlphaTools()  # reads FLASHALPHA_API_KEY
    >>> levels = tools.key_levels("AAPL")  # doctest: +SKIP
    """

    def __init__(self, api_key: str | None = None, *, max_strikes: int = 20) -> None:
        key = api_key if api_key is not None else os.environ.get(_ENV_KEY)
        if not key:
            raise FlashAlphaToolError(
                f"No FlashAlpha API key: pass api_key or set {_ENV_KEY}. "
                "Get a key at https://flashalpha.com"
            )
        if not isinstance(key, str):
            raise FlashAlphaToolError("The FlashAlpha API key must be a string")
        if not _header_safe(key):
            # A fixed text: the key itself, in any form, stays out of the message.
            raise FlashAlphaToolError(
                "The FlashAlpha API key has leading whitespace, a line break or a "
                f"non-Latin-1 character and cannot be sent as a header. Check {_ENV_KEY}."
            )
        if isinstance(max_strikes, bool) or not isinstance(max_strikes, int) or max_strikes < 1:
            raise ValueError("max_strikes must be a positive integer")
        self._api_key = key
        self.max_strikes = max_strikes
        client: FlashAlpha | None = None
        message = ""
        try:
            client = FlashAlpha(key)
        except ValueError as exc:  # a key that cannot be sent as a header
            message = _mask(exc, key)
        if client is None:
            raise FlashAlphaToolError(message) from None
        self._client = client

    def __repr__(self) -> str:
        return f"FlashAlphaTools(api_key='{_MASK}', max_strikes={self.max_strikes})"

    # internal

    def _call(self, method: str, fn: Callable[[], Any]) -> Any:
        """Run one SDK call; turn its errors into a masked FlashAlphaToolError."""
        error: FlashAlphaToolError | None = None
        try:
            return fn()
        except FlashAlphaError as exc:
            error = self._tool_error(method, exc)
        except OSError as exc:  # requests.RequestException is an OSError
            error = FlashAlphaToolError(
                f"FlashAlpha request failed ({type(exc).__name__}): {_mask(exc, self._api_key)}"
            )
        except Exception as exc:  # anything else: a fixed text, never the original message
            error = FlashAlphaToolError(
                f"FlashAlpha {method} failed unexpectedly ({type(exc).__name__})"
            )
        # Raised outside the except block so the SDK error is not kept as context.
        raise error from None

    def _tool_error(self, method: str, exc: FlashAlphaError) -> FlashAlphaToolError:
        key = self._api_key
        body = exc.response if isinstance(exc.response, dict) else {}
        status = exc.status_code
        message = _mask(exc, key) or type(exc).__name__
        required = getattr(exc, "required_plan", None) or body.get("required_plan")
        current = getattr(exc, "current_plan", None) or body.get("current_plan")
        try_instead = body.get("try_instead")
        required = _mask(required, key) if required else None
        current = _mask(current, key) if current else None
        try_instead = _mask(try_instead, key) if try_instead else None

        if status == 401:
            text = f"FlashAlpha rejected the API key (401): {message}"
        elif status == 403:
            # A 403 on a Free method (an ETF, index or 0DTE request) needs a plan
            # above Free, so the method's own plan is only a fallback above Free.
            known = PLAN_BY_METHOD.get(method)
            plan = required or (known if known != "Free" else None)
            text = f"FlashAlpha {method} needs a higher plan (403): {message.rstrip('.')}."
            if plan:
                text += f" Required plan: {plan}."
            if current:
                text += f" Current plan: {current}."
            if try_instead:
                text += f" Try instead: {try_instead}"
            required = required or plan
        elif status is None:
            text = f"FlashAlpha {method} failed: {message}"
        else:
            text = f"FlashAlpha {method} failed ({status}): {message}"
        return FlashAlphaToolError(
            text,
            status_code=status,
            required_plan=required,
            current_plan=current,
            try_instead=try_instead,
        )

    # public methods

    def key_levels(self, symbol: str) -> dict[str, Any]:
        """Key levels from options dealer positioning (Free plan).

        Calls ``GET /v1/exposure/levels/{symbol}``. The ``levels`` object holds
        ``gamma_flip``, ``call_wall``, ``put_wall``, ``max_positive_gamma``,
        ``max_negative_gamma``, ``highest_oi_strike`` and ``zero_dte_magnet``.
        Treat ``gamma_flip`` as a certified level only when ``gamma_flip_status``
        is ``"available"``.

        A Free key covers single stocks such as AAPL. ETFs such as SPY and
        indexes need the Basic plan, and CME futures (``ES=F``) need Growth.
        """
        return self._call("key_levels", lambda: self._client.exposure_levels(symbol))

    def option_expirations(self, symbol: str) -> dict[str, Any]:
        """Listed option expirations for a symbol (Free plan).

        Calls ``GET /v1/options/{ticker}`` and returns ``symbol``,
        ``expirations`` (each with ``expiration``, ``strike_count``,
        ``min_strike`` and ``max_strike``, earliest first), ``expiration_count``
        and ``next_expiration``: the first expiry after today's New York date,
        which a Free key can use with :meth:`gamma_exposure`.
        """
        meta = self._call("option_expirations", lambda: self._client.options(symbol))
        # Shaped inside _call too: a malformed response becomes a fixed, key-free text.
        return self._call("option_expirations", lambda: _expirations_view(symbol, meta))

    def gamma_exposure(self, symbol: str, expiration: str | None = None) -> dict[str, Any]:
        """Gamma exposure (GEX) by strike for one expiry (Free plan for any expiry after today on stocks).

        Calls ``GET /v1/exposure/gex/{symbol}?expiration=``. When ``expiration``
        is None, the first expiry after today's New York date is used (found
        with ``flashalpha.cli.next_expiration``, one extra request). A same-day
        (0DTE) expiry needs the Growth plan (subscribers from before 2026-03-20
        keep 0DTE access on their plan); ETFs and indexes need Basic, CME
        futures need Growth.

        Returns ``symbol``, ``expiration``, ``underlying_price``, ``as_of``,
        ``net_gex`` (dollars of dealer delta to hedge per 1% move in spot),
        ``net_gex_label``, ``gamma_flip``, ``gamma_flip_status``,
        ``strike_count`` (strikes in the response) and ``strikes``: the top
        ``max_strikes`` strikes by absolute ``net_gex``. Treat ``gamma_flip``
        as a certified level only when ``gamma_flip_status`` is ``"available"``;
        when the response gives no status, ``gamma_flip_status`` is None and a
        numeric ``gamma_flip`` is an unverified level.

        Raises
        ------
        FlashAlphaToolError
            When the request fails, or no expiry after today is listed.
        """
        if not expiration:
            meta = self._call("gamma_exposure", lambda: self._client.options(symbol))
            expiration = self._call("gamma_exposure", lambda: next_expiration(meta))
            if expiration is None:
                raise FlashAlphaToolError(
                    f"No {_mask(symbol, self._api_key)} option expiration is listed after today"
                )
        expiry = expiration
        gex = self._call(
            "gamma_exposure", lambda: self._client.gex(symbol, expiration=expiry)
        )
        return self._call(
            "gamma_exposure", lambda: _gex_view(symbol, expiry, gex, self.max_strikes)
        )

    def bsm_greeks(
        self,
        spot: float,
        strike: float,
        dte: float,
        sigma: float,
        option_type: OptionType = "call",
    ) -> dict[str, Any]:
        """Black-Scholes-Merton price and Greeks for one option (Free plan).

        Calls ``GET /v1/pricing/greeks``. ``dte`` is days to expiration and
        ``sigma`` is annualized implied volatility as a decimal (0.25 = 25%).
        Returns ``theoretical_price`` and first, second and third order Greeks
        (delta, gamma, theta per day, vega per 1 vol point, rho, vanna, charm,
        vomma, speed, zomma, color, ultima). A pure calculation: no market data.
        """
        return self._call(
            "bsm_greeks",
            lambda: self._client.greeks(
                spot=spot, strike=strike, dte=dte, sigma=sigma, type=option_type
            ),
        )

    def implied_volatility(
        self,
        spot: float,
        strike: float,
        dte: float,
        price: float,
        option_type: OptionType = "call",
    ) -> dict[str, Any]:
        """Implied volatility from an option price (Free plan).

        Calls ``GET /v1/pricing/iv``. Returns ``implied_volatility`` (decimal)
        and ``implied_volatility_pct``. The API answers ``422`` when the price
        is outside the arbitrage-free range.
        """
        return self._call(
            "implied_volatility",
            lambda: self._client.iv(
                spot=spot, strike=strike, dte=dte, price=price, type=option_type
            ),
        )

    def max_pain(self, symbol: str, expiration: str | None = None) -> dict[str, Any]:
        """Max pain analysis (Basic plan).

        Calls ``GET /v1/maxpain/{symbol}``, for one expiry when ``expiration``
        (``yyyy-MM-dd``) is given, otherwise for the full chain. Returns
        ``max_pain_strike``, the distance from spot, ``pain_curve``,
        ``oi_by_strike``, ``dealer_alignment``, ``pin_probability`` (a 0-100
        composite score, not a probability in percent) and more. CME futures
        need the Growth plan.
        """
        return self._call(
            "max_pain", lambda: self._client.max_pain(symbol, expiration=expiration or None)
        )

    def exposure_summary(self, symbol: str) -> dict[str, Any]:
        """Full exposure summary (Growth plan).

        Calls ``GET /v1/exposure/summary/{symbol}``. Returns net GEX, DEX, VEX
        and CHEX, ``gamma_flip``, ``gamma_flip_status``, the gamma ``regime``,
        dealer hedging estimates for a 1% move in spot and the 0DTE share of GEX.
        """
        return self._call(
            "exposure_summary", lambda: self._client.exposure_summary(symbol)
        )
