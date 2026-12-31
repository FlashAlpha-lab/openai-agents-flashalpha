"""An offline stand-in for ``flashalpha.FlashAlpha``.

Sample data: every value here is synthetic, made up for the tests. None of it
comes from the FlashAlpha API.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

TEST_KEY = "fa_test_SECRET_key_0123456789"


def ny_date(offset_days: int) -> str:
    """A New York date ``offset_days`` from today, as yyyy-MM-dd."""
    today = datetime.now(ZoneInfo("America/New_York")).date()
    return (today + timedelta(days=offset_days)).isoformat()


def sample_levels(symbol: str = "AAPL") -> dict[str, Any]:
    return {
        "symbol": symbol,
        "underlying_price": 100.0,
        "as_of": "2030-01-02T15:00:00Z",
        "levels": {
            "gamma_flip": 98.5,
            "gamma_flip_status": "available",
            "max_positive_gamma": 105.0,
            "max_negative_gamma": 95.0,
            "call_wall": 110.0,
            "put_wall": 90.0,
            "highest_oi_strike": 100.0,
            "zero_dte_magnet": None,
        },
    }


def sample_options(symbol: str = "AAPL") -> dict[str, Any]:
    # Deliberately out of order, with a past, a same-day and two later expiries.
    return {
        "symbol": symbol,
        "expirations": [
            {"expiration": ny_date(10), "strikes": [80.0, 90.0, 100.0, 110.0, 120.0]},
            {"expiration": ny_date(0), "strikes": [95.0, 100.0, 105.0]},
            {"expiration": ny_date(-1), "strikes": [100.0]},
            {"expiration": ny_date(3), "strikes": [90.0, 100.0, 110.0]},
        ],
        "expiration_count": 4,
        "total_contracts": 12,
    }


def sample_gex(symbol: str = "AAPL", n: int = 30) -> dict[str, Any]:
    strikes = []
    for i in range(n):
        strike = 70.0 + i * 2.0
        # Net GEX grows with distance from strike 100, with alternating sign.
        size = (abs(strike - 100.0) + 1.0) * 1_000_000.0
        net = size if i % 2 == 0 else -size
        strikes.append(
            {
                "strike": strike,
                "call_gex": max(net, 0.0),
                "put_gex": min(net, 0.0),
                "net_gex": net,
                "call_oi": 1000 + i,
                "put_oi": 900 + i,
                "call_volume": 10,
                "put_volume": 12,
                "call_oi_change": 5,
                "put_oi_change": -3,
            }
        )
    return {
        "symbol": symbol,
        "underlying_price": 100.0,
        "as_of": "2030-01-02T15:00:00Z",
        "gamma_flip": 97.0,
        "gamma_flip_status": "sensitive_root",
        "net_gex": 123_000_000.0,
        "net_gex_label": "positive",
        "strikes": strikes,
    }


def sample_greeks() -> dict[str, Any]:
    return {
        "inputs": {"spot": 100, "strike": 100, "dte": 30, "sigma": 0.2, "type": "call"},
        "theoretical_price": 2.5,
        "first_order": {"delta": 0.5, "gamma": 0.07, "theta": -0.05, "vega": 0.11, "rho": 0.04},
        "second_order": {"vanna": 0.01, "charm": 0.001, "vomma": 0.02, "dual_delta": -0.48},
        "third_order": {"speed": -0.001, "zomma": -0.01, "color": -0.0001, "ultima": -0.5},
        "additional": {"lambda": 20.0, "veta": 0.1},
    }


def sample_iv() -> dict[str, Any]:
    return {
        "inputs": {"spot": 100, "strike": 100, "dte": 30, "price": 2.5, "type": "put"},
        "implied_volatility": 0.2,
        "implied_volatility_pct": 20.0,
    }


def sample_max_pain(symbol: str = "AAPL") -> dict[str, Any]:
    return {"symbol": symbol, "underlying_price": 100.0, "max_pain_strike": 100.0, "pin_probability": 40}


def sample_summary(symbol: str = "AAPL") -> dict[str, Any]:
    return {
        "symbol": symbol,
        "underlying_price": 100.0,
        "gamma_flip": 97.0,
        "gamma_flip_status": "available",
        "regime": "positive_gamma",
        "exposures": {"net_gex": 1.0e8, "net_dex": 2.0e10, "net_vex": 3.0e7, "net_chex": 4.0e6},
    }


class FakeFlashAlpha:
    """Records calls; returns Sample data or raises the error set in ``errors``."""

    instances: list["FakeFlashAlpha"] = []
    errors: dict[str, Exception] = {}

    def __init__(self, api_key: str, **_: Any) -> None:
        self.api_key = api_key
        self.calls: list[tuple[str, tuple, dict]] = []
        FakeFlashAlpha.instances.append(self)

    def _record(self, name: str, *args: Any, **kwargs: Any) -> None:
        self.calls.append((name, args, kwargs))
        if name in FakeFlashAlpha.errors:
            raise FakeFlashAlpha.errors[name]

    def exposure_levels(self, symbol: str) -> dict[str, Any]:
        self._record("exposure_levels", symbol)
        return sample_levels(symbol)

    def options(self, ticker: str) -> dict[str, Any]:
        self._record("options", ticker)
        return sample_options(ticker)

    def gex(self, symbol: str, *, expiration: str | None = None, min_oi: int | None = None) -> dict[str, Any]:
        self._record("gex", symbol, expiration=expiration)
        return sample_gex(symbol)

    def greeks(self, **kwargs: Any) -> dict[str, Any]:
        self._record("greeks", **kwargs)
        return sample_greeks()

    def iv(self, **kwargs: Any) -> dict[str, Any]:
        self._record("iv", **kwargs)
        return sample_iv()

    def max_pain(self, symbol: str, *, expiration: str | None = None) -> dict[str, Any]:
        self._record("max_pain", symbol, expiration=expiration)
        return sample_max_pain(symbol)

    def exposure_summary(self, symbol: str) -> dict[str, Any]:
        self._record("exposure_summary", symbol)
        return sample_summary(symbol)
