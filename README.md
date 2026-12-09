# uCore-Google

Google Workspace cloud bridge and DreamBeans daily briefing extension for the uDos ecosystem.

## Capability inventory

`GET /api/google/health` and `GET /api/google/contract` carry the inventory: every
surface declares a `state`, a `reason`, and — when it is not implemented — a
`remedy`. With no `GEMINI_API_KEY` / `GOOGLE_API_KEY` the model surfaces are
`simulated` and `health.status` is `degraded`, not `ok`.

| Surface | State | Evidence |
|---|---|---|
| `editor_links` | implemented | builds docs.google.com links locally; no document bytes leave the host |
| `chat_gemini` | simulated (implemented with a key) | live Gemini call only when a key is present |
| `chat_gems` | simulated | no public Gems API; `mode=live` is refused with a remedy |
| `grounded_search` | simulated (implemented with a key) | simulated reply carries `citations: []`, never a fabricated source |
| `image` | simulated (implemented with a key) | `asset_id` is derived from the prompt hash, not the clock |
| `notebook` | simulated (implemented with a key) | simulated reply is `outcome: OUTCOME_NOT_EXECUTED` |
| `dreambeans` | implemented (snapshot-driven) | deterministic synthesis over a supplied Calendar/Gmail snapshot |
| `drive` | unavailable | no Drive transfer; see “Drive and Vault” |

## Modes and provider errors

`chat`, `grounded-search`, `image/generate` and `code/execute` take a `mode` field
that defaults to `simulated`. A `mode: "live"` request without a provider key, or
for a provider with no live path (Gems), returns **409**:

```json
{"status": "unavailable", "code": "provider_unconfigured", "provider": "gemini",
 "remedy": "Provide GEMINI_API_KEY …", "message": "…"}
```

Malformed requests — an unknown provider, an undefined `mode`, or an image preset
outside `image_presets` — return **400** `{"code": "invalid_request"}`, where the
unknown provider previously produced an uncaught `ValueError` and HTTP 500.
`POST /api/google/oauth/readiness` refuses any body carrying credentials with
**400** `{"code": "secrets_not_accepted"}` and answers `{"status": "delegated"}`
otherwise.

## Google editors
## Repository Structure

```text
/
├── udos_google/
│   └── src/
│       ├── contracts.py
│       ├── routes.py
│       └── service.py
├── tests/
│   └── test_google_bridge.py
├── pyproject.toml
├── package.json
└── README.md
```

## Run Tests

```bash
python3 -m unittest discover
```

## Host registration

The package declares itself in `ucore-extension.json` as an **optional** `plugin`
with `api_prefix: /api/google`; `register_routes(app)` registers its declared
routes plus the `google_office_open` app key, and nothing else. Registration
touches no filesystem path and reads no enable/disable state, so a host toggle
can only decide whether the routes exist.

| Host state | Behaviour | Evidence |
|---|---|---|
| enabled | Routes registered; `google_office_open` callable | `tests/test_host_registration.py::TestEnabledHostState` |
| absent | `import udos_google.routes` fails from a clean `sys.path`; the manifest is `optional`, so uCore skips it | `TestAbsentHostState` |
| disabled | The package holds no enable flag of its own, so a disabled host simply registers no route | `TestDisabledHostState` |
| unsupported | No OAuth client and no API key: `health` reports `oauth_ready: false` and `api_key_ready: false`; editor links still resolve | `TestUnsupportedHostState` |

uCore owns the enable/disable decision. Its registry currently records that
decision without consulting `extension_state.json`; that gap is uCore's, and
this package deliberately does not re-implement the flag
(see `docs/QUALIFICATION_2026-12-09.md`).

## Google editors

In uCore System → Profiles, open Manage Google OAuth. Authorize a personal
Google account if you also use a Google Apps connection. Select a Vault file to open its Google editor. Drive shortcuts open the
corresponding cloud file. Use the synced folder or a downloaded copy for local
files. Presentations offer a local Marp import first.
Use the browser’s install or add-to-dock command to install each web app.
