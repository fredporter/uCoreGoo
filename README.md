# uCore-Google

Optional Google Workspace plugin for the uDos ecosystem: editor links, Gemini
and Imagen thin slices, a snapshot-driven DreamBeans briefing and a local
Drive/Vault record boundary.

This package holds **no Google credential**, performs **no OAuth exchange**, reads
**no mailbox or calendar** and writes **nothing to Google Drive**. uCore
Connections owns authorization; uFlow owns tasks and receipts.

## Capability inventory

`GET /api/google/health` and `GET /api/google/contract` carry the inventory: every
surface declares a `state`, a `reason` and — when it is not implemented — a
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
| `dreambeans` | implemented | deterministic synthesis over a supplied Calendar/Gmail snapshot |
| `drive` | implemented (local records only) | account-scoped record store, read-only preview, `remote_state: not_attempted` |

Evidence: `tests/test_provider_availability.py`, `tests/test_dreambeans.py`,
`tests/test_drive_boundary.py`, `tests/test_google_bridge.py`.

## Modes and provider errors

`chat`, `grounded-search`, `image/generate` and `code/execute` take a `mode` field
that defaults to `simulated`. A `mode: "live"` request without a provider key, or
for a provider with no live path (Gems), returns **409**:

```json
{"status": "unavailable", "code": "provider_unconfigured", "provider": "gemini",
 "remedy": "Provide GEMINI_API_KEY …", "message": "…"}
```

Malformed requests — an unknown provider, an undefined `mode`, or an image preset
outside `image_presets` — return **400** `{"code": "invalid_request"}`. The
simulated payloads keep the fields consumers already read (`status`, `summary`,
`citations`, `asset_id`, `style_preset`, `output`, `outcome`) and add `mode` and
`simulated: true`. The same failure modes are exercised over HTTP in
`tests/test_provider_availability.py`.

## OAuth ownership

`POST /api/google/oauth/readiness` delegates in place: it returns
`{"status": "delegated", "ready": false, "delegated_to": "uCore Connections"}`
with a remedy, and refuses any body that carries credentials with **400**
`{"code": "secrets_not_accepted"}`. The contract advertises
`token_ownership: "ucore_secret_store"` and only the scopes this package uses
(`openid`, `userinfo.email`) — never `drive.file`.

## DreamBeans briefing

`GET /api/google/dreambeans/briefing` reads no Gmail, Calendar or vault content.
It answers `{"status": "needs_snapshot"}` with an empty briefing and a remedy.
`POST /api/google/dreambeans/briefing` accepts the snapshot uCore already owns:

```json
{"date": "2026-12-09", "timezone": "Europe/London", "profile": "work",
 "accounts": [{"provider": "google", "account": "work@example.com",
               "kind": "calendar", "records": [{"remote_id": "evt-1",
               "title": "Standup", "start": "09:00", "date": "2026-12-09"}]}],
 "goals": ["Ship the qualification doc"]}
```

Synthesis is a pure function (`udos_google/src/dreambeans.py`): no filesystem, no
network, no database and no task writes.

- Items carry `provenance: {provider, account, kind, remote_id}`; the same
  `remote_id` in two accounts stays two items, while a duplicate inside one
  account is folded into one item with `duplicates: n`.
- Ordering is deterministic, so the same snapshot twice is byte-identical
  (retry-safe).
- `snapshot_digest` identifies snapshot *content*, not array order: reversing
  `accounts`, the `records` inside an account, or `goals` quotes the same digest
  and returns a byte-identical briefing, while any changed field changes it. No
  uFlow consumer reads the digest yet, so this changes nothing on disk.
- `local_state: "not_persisted"`, `remote_state: "not_applicable"` — no state
  claims `pending` or `synced`.
- `receipt: {schema: "dreambeans.briefing/1", snapshot_digest, item_count, profile}`
  is metadata for a uFlow receipt. No uFlow task is created and no
  `YYYY-MM-DD.yaml` bean file is written.

## Drive and Vault

Drive/Vault *transfer* is not implemented here and no advertised OAuth scope
covers Drive. What remains is a local record store under
`$UDOS_HOME/google/drive_records.json`:

| Route | Effect |
|---|---|
| `POST /api/google/drive/preview` | read-only comparison of one account's vault collection (`new` / `changed` / `unchanged`) |
| `POST /api/google/drive/record` | records local content for one explicit account; never uploads |
| `GET /api/google/drive/status` | read-only view of the recorded documents |

- Records are keyed by `(account, document_id)`, so two accounts never share a
  revision.
- `revision` only moves when the checksum changes, so a retry is a no-op.
- `local_state` is always `recorded` and `remote_state` is always
  `not_attempted` — never `pending`, never `synced`.
- An omitted `account` is a 400; the default preview root is `~/Documents/Vault`.
- `drive_disconnect` is a no-op service hook: uCore Connections owns the
  credential, so this package has nothing to revoke and touches no credential
  store.

## Editor links

`app["google_office_open"]` builds a `docs.google.com` editor link for a local
file, carrying `authuser` when an account is supplied and resolving `.gdoc`,
`.gsheet`/`.sheets` and `.gslides`/`.slides` shortcuts. Non-Google URLs are
rejected, and no file bytes are uploaded.

In uCore System → Profiles, open Manage Google OAuth. Authorize a personal
Google account if you also use a Google Apps connection. Select a Vault file to
open its Google editor. Drive shortcuts open the corresponding cloud file. Use
the synced folder or a downloaded copy for local files. Presentations offer a
local Marp import first. Use the browser’s install or add-to-dock command to
install each web app.

## Host registration

The package declares itself in `ucore-extension.json` as an **optional** `plugin`
with `api_prefix: /api/google`. `register_routes(app)` registers its declared
routes plus the `google_office_open` app key, and nothing else; registration
touches no filesystem path and reads no enable/disable state, so a host toggle
can only decide whether the routes exist.

| Host state | Behaviour | Evidence |
|---|---|---|
| enabled | Routes registered; `google_office_open` callable | `tests/test_host_registration.py::TestEnabledHostState` |
| absent | `import udos_google.routes` fails from a clean `sys.path`; the manifest is `optional`, so uCore skips it | `TestAbsentHostState` |
| disabled | The package holds no enable flag, so a disabled host simply registers no route | `TestDisabledHostState` |
| unsupported | No OAuth client and no API key: `health` reports `oauth_ready: false` and `api_key_ready: false`; editor links still resolve | `TestUnsupportedHostState` |

That file also mirrors uCore's manifest contract (`ALLOWED_MANIFEST_FIELDS`,
`REQUIRED_MANIFEST_FIELDS`, dotted-path rules) so the manifest is checked without
a uCore checkout. The authoritative validators are run from uCore and recorded in
`docs/QUALIFICATION_2026-12-09.md`.

uCore owns the enable/disable decision. Its registry records that decision
without consulting `extension_state.json`; that gap is uCore's, and this package
deliberately does not re-implement the flag.

## Repository structure

```text
/
├── udos_google/
│   ├── __init__.py          # setup() entrypoint
│   ├── routes.py            # route_registrar entrypoint
│   └── src/
│       ├── capabilities.py  # implemented / simulated / unavailable inventory
│       ├── contracts.py     # advertised scopes, models, presets, ownership
│       ├── dreambeans.py    # pure snapshot-to-briefing synthesis
│       ├── drive.py         # local, account-scoped record store
│       ├── office.py        # editor-link builder
│       ├── routes.py        # handlers and aiohttp registration
│       └── service.py       # provider paths, simulated payloads, delegation
├── tests/
│   ├── test_dreambeans.py
│   ├── test_drive_boundary.py
│   ├── test_google_bridge.py
│   ├── test_host_registration.py
│   └── test_provider_availability.py
├── .github/workflows/ci.yml
├── docs/QUALIFICATION_2026-12-09.md
├── pyproject.toml
├── ucore-extension.json
└── README.md
```

## Tests

```bash
python3 -m unittest discover
```

The suite is self-contained: every assertion runs against a `TemporaryDirectory`,
patches `HOME`/`UDOS_HOME` where a path matters, and sends no real message, uses
no credential and performs no outbound call.

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and on pull requests, so a
pushed commit has an Actions receipt to review. The concurrency group is keyed on
`github.sha` for pushes, which means a push never cancels a sibling run; only
pull-request runs supersede each other.

One `tests` job runs per Python version (`3.12`, the declared floor, and `3.13`),
and each step replays a check that is also runnable by hand:

| Step | Command |
|---|---|
| Reject tracked generated files | `git ls-files \| grep -Ei '(__pycache__\|\.pyc$\|\.DS_Store\|\.egg-info\|(^\|/)dist/)'` must find nothing |
| Byte-compile | `python -m compileall -q udos_google tests` |
| Suite | `python -m unittest discover -v` |
| Build the wheel | `python -m pip wheel . --no-deps -w "$RUNNER_TEMP/dist"` |
| Install and import the wheel | `pip install --no-deps dist/*.whl` then `import udos_google` from **outside** the checkout |

The import step runs from a directory outside the working copy so it resolves the
installed wheel instead of the source directory; that is what makes the packaging
check meaningful. Building in-tree leaves `build/` and `*.egg-info/` behind, so
both are ignored and neither is tracked.
