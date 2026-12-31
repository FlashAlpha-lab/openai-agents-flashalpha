"""FlashAlphaTools plain methods, offline. All data is synthetic Sample data."""

from __future__ import annotations

import pytest
from flashalpha import (
    AuthenticationError,
    FlashAlphaError,
    NotFoundError,
    RateLimitError,
    TierRestrictedError,
)

from openai_agents_flashalpha import FlashAlphaToolError, FlashAlphaTools

from .fakes import TEST_KEY, ny_date


def test_key_from_argument(fake):
    tools = FlashAlphaTools(TEST_KEY)
    assert fake.instances[-1].api_key == TEST_KEY
    assert tools.max_strikes == 20


def test_key_from_environment(fake, monkeypatch):
    monkeypatch.setenv("FLASHALPHA_API_KEY", TEST_KEY)
    FlashAlphaTools()
    assert fake.instances[-1].api_key == TEST_KEY


def test_missing_key_raises(fake):
    with pytest.raises(FlashAlphaToolError, match="FLASHALPHA_API_KEY"):
        FlashAlphaTools()


@pytest.mark.parametrize("bad", [0, -1, True, 2.5])
def test_max_strikes_validated(fake, bad):
    with pytest.raises(ValueError):
        FlashAlphaTools(TEST_KEY, max_strikes=bad)


def test_repr_hides_key(fake):
    tools = FlashAlphaTools(TEST_KEY, max_strikes=7)
    assert TEST_KEY not in repr(tools)
    assert TEST_KEY not in str(tools)
    assert repr(tools) == "FlashAlphaTools(api_key='***', max_strikes=7)"


def test_key_levels(fake):
    out = FlashAlphaTools(TEST_KEY).key_levels("AAPL")
    assert out["symbol"] == "AAPL"
    assert out["levels"]["call_wall"] == 110.0
    assert out["levels"]["gamma_flip_status"] == "available"
    assert fake.instances[-1].calls == [("exposure_levels", ("AAPL",), {})]


def test_option_expirations_sorted_with_next(fake):
    out = FlashAlphaTools(TEST_KEY).option_expirations("AAPL")
    dates = [row["expiration"] for row in out["expirations"]]
    assert dates == sorted(dates)
    assert out["expiration_count"] == 4
    assert out["next_expiration"] == ny_date(3)
    later = next(row for row in out["expirations"] if row["expiration"] == ny_date(10))
    assert later == {"expiration": ny_date(10), "strike_count": 5, "min_strike": 80.0, "max_strike": 120.0}


def test_gamma_exposure_uses_next_expiry(fake):
    out = FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL")
    calls = fake.instances[-1].calls
    assert calls[0] == ("options", ("AAPL",), {})
    # Not the past expiry, not today's (0DTE needs Growth): the first one after today.
    assert calls[1] == ("gex", ("AAPL",), {"expiration": ny_date(3)})
    assert out["expiration"] == ny_date(3)


def test_gamma_exposure_explicit_expiry_is_one_request(fake):
    out = FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert fake.instances[-1].calls == [("gex", ("AAPL",), {"expiration": "2030-01-18"})]
    assert out["expiration"] == "2030-01-18"


def test_gamma_exposure_trims_to_top_abs_net_gex(fake):
    out = FlashAlphaTools(TEST_KEY, max_strikes=5).gamma_exposure("AAPL", "2030-01-18")
    assert out["strike_count"] == 30
    assert len(out["strikes"]) == 5
    sizes = [abs(row["net_gex"]) for row in out["strikes"]]
    assert sizes == sorted(sizes, reverse=True)
    # Strikes furthest from 100 carry the largest |net_gex| in the sample.
    assert out["strikes"][0]["strike"] == 70.0
    # The top five come from the whole list, both ends of it, not its first rows.
    assert {row["strike"] for row in out["strikes"]} == {70.0, 72.0, 74.0, 126.0, 128.0}
    assert any(row["net_gex"] < 0 for row in out["strikes"])
    assert out["net_gex"] == 123_000_000.0
    assert out["gamma_flip"] == 97.0
    assert out["gamma_flip_status"] == "sensitive_root"
    assert set(out) == {
        "symbol", "expiration", "underlying_price", "as_of", "net_gex", "net_gex_label",
        "gamma_flip", "gamma_flip_status", "strike_count", "strikes",
    }


def test_gamma_exposure_default_keeps_20(fake):
    out = FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert len(out["strikes"]) == 20


def test_gamma_exposure_no_later_expiry(fake, monkeypatch):
    def only_past(self, ticker):
        return {"symbol": ticker, "expirations": [{"expiration": ny_date(-2), "strikes": [1.0]}]}

    monkeypatch.setattr(fake, "options", only_past)
    with pytest.raises(FlashAlphaToolError, match="No AAPL option expiration"):
        FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL")


def test_bsm_greeks_passes_inputs(fake):
    out = FlashAlphaTools(TEST_KEY).bsm_greeks(100, 105, 30, 0.2, "put")
    assert out["first_order"]["delta"] == 0.5
    assert fake.instances[-1].calls == [
        ("greeks", (), {"spot": 100, "strike": 105, "dte": 30, "sigma": 0.2, "type": "put"})
    ]


def test_implied_volatility_passes_inputs(fake):
    out = FlashAlphaTools(TEST_KEY).implied_volatility(100, 100, 30, 2.5)
    assert out["implied_volatility"] == 0.2
    assert fake.instances[-1].calls == [
        ("iv", (), {"spot": 100, "strike": 100, "dte": 30, "price": 2.5, "type": "call"})
    ]


def test_max_pain_and_summary(fake):
    tools = FlashAlphaTools(TEST_KEY)
    assert tools.max_pain("AAPL")["max_pain_strike"] == 100.0
    assert tools.max_pain("AAPL", "2030-01-18")["symbol"] == "AAPL"
    assert tools.exposure_summary("AAPL")["regime"] == "positive_gamma"
    assert fake.instances[-1].calls == [
        ("max_pain", ("AAPL",), {"expiration": None}),
        ("max_pain", ("AAPL",), {"expiration": "2030-01-18"}),
        ("exposure_summary", ("AAPL",), {}),
    ]


# Errors


def _raise(fake, method, error):
    fake.errors[method] = error


def test_auth_error_masked(fake):
    _raise(fake, "exposure_levels", AuthenticationError(f"Invalid API key {TEST_KEY}", status_code=401))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).key_levels("AAPL")
    err = info.value
    assert TEST_KEY not in str(err)
    assert "***" in str(err)
    assert err.status_code == 401
    assert err.__cause__ is None
    assert err.__context__ is None
    assert err.__suppress_context__ is True


def test_403_names_plan_and_try_instead(fake):
    body = {
        "error": "symbol_not_in_free_universe",
        "message": "SPY needs the Basic plan",
        "current_plan": "free",
        "required_plan": "basic",
        "try_instead": "/v1/exposure/gex/AAPL?expiration=YYYY-MM-DD",
    }
    _raise(
        fake,
        "gex",
        TierRestrictedError(
            body["message"], status_code=403, response=body,
            current_plan="free", required_plan="basic",
        ),
    )
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure("SPY", "2030-01-18")
    err = info.value
    text = str(err)
    assert "403" in text
    assert "Required plan: basic" in text
    assert "Try instead: /v1/exposure/gex/AAPL" in text
    assert err.required_plan == "basic"
    assert err.current_plan == "free"
    assert err.try_instead.startswith("/v1/exposure/gex/AAPL")


def test_403_without_required_plan_uses_known_plan(fake):
    _raise(fake, "exposure_summary", TierRestrictedError("Requires Growth", status_code=403, response={}))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).exposure_summary("AAPL")
    assert "Required plan: Growth" in str(info.value)
    assert info.value.required_plan == "Growth"
    assert info.value.try_instead is None


def test_403_on_free_method_never_names_free_as_required(fake):
    # A same-day expiry on a Free key: the body may carry no required_plan.
    _raise(fake, "gex", TierRestrictedError("0DTE requires Growth.", status_code=403, response={}))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", ny_date(0))
    text = str(info.value)
    assert "Required plan: Free" not in text
    assert ".." not in text
    assert info.value.required_plan is None
    assert info.value.status_code == 403


def test_gamma_exposure_empty_and_malformed_strikes(fake, monkeypatch):
    def odd_gex(self, symbol, *, expiration=None, min_oi=None):
        return {
            "symbol": symbol,
            "net_gex": 0,
            "strikes": [
                {"strike": 1.0, "net_gex": None},
                "not a row",
                {"strike": 2.0, "net_gex": float("nan")},
                {"strike": 3.0, "net_gex": -5.0},
            ],
        }

    monkeypatch.setattr(fake, "gex", odd_gex)
    out = FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert out["strike_count"] == 3
    assert out["strikes"][0]["strike"] == 3.0
    assert out["net_gex"] == 0
    assert out["gamma_flip"] is None and out["gamma_flip_status"] is None

    monkeypatch.setattr(fake, "gex", lambda self, symbol, **kw: {"symbol": symbol, "strikes": None})
    empty = FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert empty["strikes"] == [] and empty["strike_count"] == 0


@pytest.mark.parametrize("bad", [None, ["not", "a", "dict"], {"expirations": 5}])
def test_malformed_options_response_is_fixed_text(fake, monkeypatch, bad):
    monkeypatch.setattr(fake, "options", lambda self, ticker: bad)
    tools = FlashAlphaTools(TEST_KEY)
    with pytest.raises(FlashAlphaToolError) as info:
        tools.option_expirations("AAPL")
    assert "option_expirations failed unexpectedly" in str(info.value)
    assert info.value.__context__ is None
    # next_expiration may refuse the response or find no expiry: a FlashAlphaToolError either way.
    with pytest.raises(FlashAlphaToolError) as info:
        tools.gamma_exposure("AAPL")
    assert info.value.__context__ is None


def test_malformed_gex_response_is_fixed_text(fake, monkeypatch):
    monkeypatch.setattr(fake, "gex", lambda self, symbol, **kw: None)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert str(info.value) == "FlashAlpha gamma_exposure failed unexpectedly (AttributeError)"


def test_next_expiration_error_is_fixed_text(fake, monkeypatch):
    # Valid metadata, but the expiry helper itself fails with the key in its text.
    from openai_agents_flashalpha import client as client_module

    def broken(meta):
        raise RuntimeError(f"helper detail {TEST_KEY}")

    monkeypatch.setattr(client_module, "next_expiration", broken)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL")
    assert str(info.value) == "FlashAlpha gamma_exposure failed unexpectedly (RuntimeError)"
    assert TEST_KEY not in repr(info.value)
    assert info.value.__context__ is None


def test_no_expiry_error_masks_key_passed_as_symbol(fake, monkeypatch):
    from openai_agents_flashalpha import client as client_module

    monkeypatch.setattr(client_module, "next_expiration", lambda meta: None)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure(TEST_KEY)
    assert str(info.value) == "No *** option expiration is listed after today"
    assert TEST_KEY not in repr(info.value)


def test_lowercase_url_escapes_of_key_are_masked(fake):
    key = "fa_test+key/with=signs"  # synthetic
    lower = "fa_test%2bkey%2fwith%3dsigns"
    upper = "fa_test%2Bkey%2Fwith%3Dsigns"
    _raise(fake, "exposure_levels", FlashAlphaError(f"GET /x?apiKey={lower} and {upper}", status_code=500))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(key).key_levels("AAPL")
    text = str(info.value) + repr(info.value)
    for form in (key, lower, upper):
        assert form not in text, form
    assert "apiKey=*** and ***" in str(info.value)


def test_403_masks_key_in_every_field(fake):
    body = {"required_plan": f"basic {TEST_KEY}", "try_instead": f"/x?apiKey={TEST_KEY}"}
    _raise(
        fake,
        "max_pain",
        TierRestrictedError(f"no {TEST_KEY}", status_code=403, response=body, required_plan=body["required_plan"]),
    )
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).max_pain("AAPL")
    err = info.value
    for value in (str(err), err.required_plan, err.try_instead, repr(err)):
        assert TEST_KEY not in value


@pytest.mark.parametrize(
    "error, status",
    [
        (NotFoundError("No data", status_code=404), 404),
        (RateLimitError("Too many", status_code=429, retry_after=5), 429),
        (FlashAlphaError("Bad expiration", status_code=400), 400),
    ],
)
def test_other_errors_wrapped(fake, error, status):
    _raise(fake, "gex", error)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).gamma_exposure("AAPL", "2030-01-18")
    assert info.value.status_code == status
    assert f"({status})" in str(info.value)


def test_network_error_wrapped_and_masked(fake):
    _raise(fake, "iv", ConnectionError(f"connection refused for {TEST_KEY}"))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).implied_volatility(100, 100, 30, 2.5)
    assert TEST_KEY not in str(info.value)
    assert info.value.status_code is None


@pytest.mark.parametrize("bad", ["fa_bad\nkey", "fa_bad\r\nkey", " fa_bad_key", "fa_bad_key\n", "fa_bad€key"])
def test_bad_header_key_masked(monkeypatch, bad):
    # A key that cannot be sent as a header gets a fixed message, with no form of the key.
    monkeypatch.delenv("FLASHALPHA_API_KEY", raising=False)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(bad)
    err = info.value
    for text in (str(err), repr(err)):
        assert "fa_bad" not in text
        assert repr(bad)[1:-1] not in text
    assert "cannot be sent as a header" in str(err)
    assert err.__context__ is None


def test_non_string_key_rejected(fake):
    with pytest.raises(FlashAlphaToolError, match="string"):
        FlashAlphaTools(12345)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "key",
    ['fa_key"quote', "fa_key\\slash", "fa_key with space", "fa_key\tTab", "fa_kéy"],
)
def test_escaped_key_forms_masked(fake, key):
    # Error texts can carry the key JSON-escaped, repr-escaped or URL-encoded.
    import json
    from urllib.parse import quote, quote_plus

    forms = [key, json.dumps(key)[1:-1], repr(key)[1:-1], quote(key, safe=""), quote_plus(key, safe="")]
    _raise(fake, "exposure_levels", AuthenticationError(" | ".join(forms), status_code=401))
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(key).key_levels("AAPL")
    for text in (str(info.value), repr(info.value)):
        assert "fa_k" not in text, text


@pytest.mark.parametrize(
    "error",
    [
        RuntimeError(f"internal detail {TEST_KEY}"),
        UnicodeEncodeError("latin-1", TEST_KEY, 0, 1, "ordinal not in range"),
        KeyError(TEST_KEY),
    ],
)
def test_unexpected_error_is_fixed_text(fake, error):
    _raise(fake, "exposure_levels", error)
    with pytest.raises(FlashAlphaToolError) as info:
        FlashAlphaTools(TEST_KEY).key_levels("AAPL")
    err = info.value
    assert str(err) == f"FlashAlpha key_levels failed unexpectedly ({type(error).__name__})"
    assert TEST_KEY not in repr(err)
    assert err.__context__ is None and err.__cause__ is None
