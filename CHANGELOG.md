# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.2] - 2026-12-31

The first release on PyPI. 0.1.0 and 0.1.1 were tagged, but PyPI refused both uploads
(HTTP 429 Too Many Requests) and neither ever reached PyPI, so
`pip install openai-agents-flashalpha` starts at 0.1.2. No interface change:
`FlashAlphaTools`, `flashalpha_tools`, `FlashAlphaToolError`, the tool names, the
endpoints and the return shapes are the same as in 0.1.1.

### Added

- An offline test that the version in `pyproject.toml` equals
  `openai_agents_flashalpha.__version__` and that this CHANGELOG has a heading for it.
- `tzdata` as a dependency, so `option_expirations` and `gamma_exposure` without an
  expiration can find today's New York date on systems without time zone data, such as
  minimal Linux images.

### Changed

- The README Install section says that 0.1.2 is the first version on PyPI.
- The README says that the Greeks and implied volatility are computed from the inputs you
  pass, not from the options chain, and that the same-day (0DTE) rule for Growth covers GEX
  and key levels requests.
- The offline network guard in the tests lets asyncio connect its internal loopback socket
  pair, so the tool tests also run on Windows.

## [0.1.1] - 2026-12-31 (not on PyPI)

Prepared as the first release on PyPI, but its upload was refused (HTTP 429) and never
reached PyPI; 0.1.2 carries the same interface. The 0.1.0 tag also never reached PyPI. No interface
change: `FlashAlphaTools`, `flashalpha_tools`, `FlashAlphaToolError`, the tool names and
the return shapes are the same as in 0.1.0.

### Added

- README section "Tracing and your API key": the OpenAI Agents SDK records tool errors on
  trace spans that are exported to OpenAI, `FlashAlphaTools` turns every exception into
  key-free text inside its own client before the SDK sees it, and
  `set_tracing_disabled(True)` turns tracing off.
- An offline test that invokes a tool through `on_invoke_tool` with a fake SDK client whose
  error text holds the key, and checks the returned text, every recorded span error, the
  exported spans and the log output for the key (with an in-memory trace processor).

### Changed

- The README quickstart test keeps a literal copy of the quickstart, checks the README
  block equals it and checks its syntax with `ast.parse` only.
- Package keywords add "options greeks".

### Fixed

- `option_expirations` and `gamma_exposure` now shape the API response inside the same
  error handling as the request, so a malformed response raises `FlashAlphaToolError` with
  a fixed text that names only the error type, instead of a raw `AttributeError` or
  `TypeError`.
- The key mask also covers URL-encoded forms of the key written with lowercase escapes
  (`%2b` as well as `%2B`).
- The "no expiration after today" error masks the key if it was passed as the symbol, and
  an invalid `tier` error no longer repeats the value given, so a key passed as `tier` by
  mistake stays out of the text.
- The README, `llms.txt` and the `FlashAlphaToolError` docstring say that `required_plan`
  can be None on a `403` when neither the API nor the method's own plan names one.

## [0.1.0] - 2026-12-31 (not on PyPI)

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
