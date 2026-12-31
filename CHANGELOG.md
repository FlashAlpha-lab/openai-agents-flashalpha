# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-31

### Added

- First release: OpenAI Agents SDK tools for the FlashAlpha options analytics API.
- `FlashAlphaTools(api_key=None, *, max_strikes=20)` with plain methods that return dicts:
  `key_levels`, `option_expirations`, `gamma_exposure`, `bsm_greeks`, `implied_volatility`
  (Free plan), `max_pain` (Basic) and `exposure_summary` (Growth). The key comes from the
  argument or `FLASHALPHA_API_KEY` and is masked in the repr.
- `gamma_exposure` picks the first expiry after today's New York date when no expiration is
  given, and returns `net_gex`, `gamma_flip`, `gamma_flip_status` and the top `max_strikes`
  strikes by absolute net GEX.
- `flashalpha_tools(api_key=None, tier="free")` returns `agents.FunctionTool` objects
  (`flashalpha_key_levels` and so on) for the Free, Basic or Growth plan. The API key is
  bound in a closure and is never a tool parameter.
- `FlashAlphaToolError`: SDK errors re-raised with the API key masked. A 403 names the
  required plan and the API's `try_instead` suggestion. Inside an agent the masked text is
  returned to the model. Any other error becomes a fixed text that names only its type, and
  a key that cannot be sent as a header is refused with a fixed message.
- The agent tools run each blocking API call in a worker thread, off the event loop.
