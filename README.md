# uCore-Google

Google Workspace cloud bridge and DreamBeans daily briefing extension for the uDos ecosystem.

## Purpose & Scope

This extension connects the sovereign uCore runtime with personal Google services and daily autonomous planning:

- **DreamBeans Daily Briefing:** Synthesizes calendar schedules, unread inbox priorities, and personal goals into actionable morning task beans linked directly into `app.flow`.
- **Truth in Reporting:** Clearly distinguishes local staging from remote upload status (`locally_recorded` vs `remote_upload: pending/synced`).
- **Drive & Vault Sync:** Bidirectional document mirror contracts between local `~/Vault` and Google Drive.
- **Gemini & Gems Integration:** Thin-slice route contracts for Gemini multimodal models and Google Gems.
- **OAuth Scope Governance:** Explicit local token storage and scope boundaries fail closed when unauthenticated.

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
with `api_prefix: /api/google`; `register_routes(app)` registers exactly nine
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
