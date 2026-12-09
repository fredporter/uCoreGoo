# uCore-Google qualification — 2026-12-09

Repository: `/Users/fredbook/Code/uCoreGoo` (branch `main`).
Round: uEngineering — backlog characterisation and evidence alignment.

All commands below are reproducible from the repository root unless a different
working directory is named. Nothing outside this repository was modified: the
uCore checks are read-only runs.

## 1. Baseline evidence

| Command | Result |
|---|---|
| `git log -3 --oneline` | `c130902`, `14e3df8`, `d5a18b4` (pre-round) |
| `git status --porcelain` | empty (clean tree, no branch, no worktree) |
| `python3 -m unittest discover` | 11 tests, OK (pre-round) |
| `python3 -m unittest discover` | 68 tests, OK (post-round) |

A uCore server was **not** listening during this round (`curl -m 2
http://127.0.0.1:8000/api/extensions/status` → connection refused), so no live
`/api/google/health` capture is claimed. Live behavioural claims rest on the HTTP
tests in `tests/test_provider_availability.py`, `tests/test_dreambeans.py` and
`tests/test_drive_boundary.py`, which drive the registered aiohttp application.

## 2. Ownership before any route change

| Concern | Owner | What this package does |
|---|---|---|
| Connection records, enable/disable, account selection | uCore | models no account or connection |
| OAuth app config, PKCE, one-use state, encrypted refresh tokens | uCore Connections | stores no token, performs no exchange, advertises `delegated_to` |
| Scope enforcement | uCore | advertises only `openid` and `userinfo.email`; `drive.file` removed |
| Calendar/Mail/Contacts import and reconcile | uCore | consumes a supplied snapshot only; never opens `connections.sqlite3` |
| Drive notes and files | uCore Connections | no Drive transfer; a local, account-scoped record store only |
| Editor links (`google_office_open`) | uCoreGoo | retained, qualified in `office.py` |
| Gemini / Gems / notebook thin slices | uCoreGoo | retained and labelled simulated or live |
| DreamBeans synthesis | uCoreGoo | retained; snapshot input; no task writes |
| Tasks, runs, receipts | uFlow | emits receipt *metadata* only; materialisation deferred |
| Extension enable/disable enforcement | uCore | recorded as a uCore defect; no local flag implemented |

## 3. Host registration (four states)

`tests/test_host_registration.py` mirrors uCore's manifest contract locally
(`backend/app/extensions/manifest.py`: `ALLOWED_MANIFEST_FIELDS`,
`REQUIRED_MANIFEST_FIELDS`, dotted-path rules) and asserts a route-set equality,
not a substring check.

| State | Assertion |
|---|---|
| enabled | manifest fields ⊆ allowed, `optional: true`, `kind: plugin`, `api_prefix: /api/google`, dependencies ⊆ uCore built-ins; `register_routes(app)` produces exactly the declared routes and a callable `app["google_office_open"]` |
| absent | `import udos_google.routes` from a neutral cwd with `PYTHONPATH` stripped raises `ModuleNotFoundError`; the manifest is optional, so the host skips rather than fails |
| disabled | no package source mentions `extension_state`, `enabled_extensions`, `disabled_extensions` or `is_enabled`; a host that never calls the registrar registers no `/api/google` route |
| unsupported | no OAuth client and no API key: `oauth_ready: false`, `api_key_ready: false`, `health.status: degraded`, editor links still resolve without `authuser` |

Registration is also asserted to create no file and to read no
`extension_state.json` (`UDOS_HOME` stays empty).

## 4. Capability inventory

Surfaces: `editor_links`, `chat_gemini`, `chat_gems`, `grounded_search`, `image`,
`notebook`, `dreambeans`, `drive`. Each entry carries `state`, `reason` and, when
not implemented, `remedy` (`udos_google/src/capabilities.py`).

- `health.status` is `degraded` without a provider key and `ok` with one;
  `capabilities` is the authoritative per-surface answer in both cases.
- `live_surfaces` is derived from the inventory, never hand-written.
- `chat_gems` is `simulated` even with a key: Gems has no public API, so a
  `mode: "live"` request is a 409, not an invented success.
- Simulated payloads keep every field consumers read and add `mode: "simulated"`
  and `simulated: true`; the fabricated `example.org` citation and the
  `time.time()`-derived `asset_id` are gone.
- Unknown provider / undefined mode / unknown preset → 400 (previously the
  unknown provider escaped as an uncaught `ValueError`, HTTP 500).
- `mode: "live"` without a key, or for Gems → 409
  `{"status": "unavailable", "code": "provider_unconfigured", "provider", "remedy"}`.

## 5. DreamBeans qualification

`udos_google/src/dreambeans.py` is a pure function over a supplied snapshot
(`date`, `timezone`, `profile`, `accounts[{provider, account, kind, records}]`,
`goals`). `tests/test_dreambeans.py` proves:

| Property | Test |
|---|---|
| no invented content | `GET` answers `needs_snapshot` with empty buckets; the old hard-coded goals and the unwritten `YYYY-MM-DD.yaml` path are removed |
| determinism | the same snapshot twice is byte-identical (`json.dumps(..., sort_keys=True)`) and the digest matches `snapshot_digest()` |
| provenance | every item carries `{provider, account, kind, remote_id}` |
| two-account isolation | the same `remote_id` in two accounts stays two items with distinct `account` provenance |
| duplicate / retry | a duplicate inside one account folds into one item with `duplicates: 2`; a retry adds nothing |
| local vs remote | `local_state: not_persisted`, `remote_state: not_applicable`; the payload contains neither `pending` nor `synced` |
| uFlow receipt | `receipt: {schema: dreambeans.briefing/1, snapshot_digest, item_count, profile}` and no `task`/`task_id`/`run_id` key — no task is created |
| no I/O | module source contains no `socket`, `urllib`, `http`, `requests`, `aiohttp`, `pathlib`, `open(` or `os.environ`; after a build `UDOS_HOME` is still empty |

## 6. Drive / Vault boundary

Decision taken: **keep the local store, made honest** (the option the round
brief describes: explicit account, collection preview, two-account isolation,
conflict/retry, disconnect). `udos_google/src/drive.py`:

- records keyed by `(account, document_id)`; `revision` moves only when the
  checksum changes (retry is a no-op, changed content is `+1`);
- `local_state: recorded`, `remote_state: not_attempted` — never `pending` or
  `synced`; the old `remote_upload` key no longer exists;
- explicit `account` required for record and preview (`400 invalid_request`);
- default preview root `~/Documents/Vault` (workspace contract), not `~/Vault`;
- preview and status are read-only (no store file is created);
- `disconnect` is a no-op: `credentials_touched: false`, no credential file, no
  record deleted;
- no advertised scope covers Drive (`drive.file` removed from the contract);
- the module contains no `aiohttp`, `socket`, `urllib`, `requests` or `https://`,
  and the store survives a `socket.create_connection` guard that raises.

Registered boundary routes: `POST /api/google/drive/preview`,
`POST /api/google/drive/record` (local only) and `GET /api/google/drive/status`.
The former `/drive/sync`, `/drive/scan` and `/drive/sync/{id}` paths are gone, as
are `capture_daily_bean`, `drive_sync`, `sync_vault_directory`,
`get_vault_sync_status`, `get_drive_record` and `list_drive_records`.

## 7. uCore-owned defects (recorded, not fixed here)

1. The extension registry records an enable/disable decision without consulting
   `extension_state.json`, so a disabled extension is not actually withheld.
2. `load_all` runs before the `sys.path` insert, so a plugin `setup()` never runs.
3. `config/capability_requirements.json` requires global `GOOGLE_CLIENT_ID`,
   `GOOGLE_CLIENT_SECRET` and `GOOGLE_REFRESH_TOKEN` for `google_ai_bridge`, which
   contradicts the per-connection encrypted-token model in
   `docs/plans/CONNECTIONS_AND_USER_SETUP_2026-11-09.md` and would 412 a
   correctly authorized user.
4. `office_api` selects `accounts[0]` only when exactly one account exists.
5. ApiBridge does not surface `simulated` / `unavailable` to the user.
6. `docs/EXTENSION_REGISTER.md` qualification wording and the manifest version
   field belong to a separate cross-repo card.

## 8. Deferred (explicitly out of scope this round)

1. Live Google authorization and live Gmail/Calendar import.
2. Live Gemini/Imagen/notebook calls exercised against a real key.
3. Remote Drive/Vault writes and any `synced` state.
4. Real uFlow task creation and run receipts from DreamBeans.
5. Credential entry of any kind, in any form, in this repository.
6. `package.json` declared `main: dist/index.js` (no such file) and repeated the
   `python3 -m unittest discover` script that `pyproject.toml` already owns: a
   leftover npm manifest for a Python package. It was removed in round 2 (§12).

## 9. Verification log

```text
$ python3 --version
Python 3.15.2
$ /Users/fredbook/Code/uCore/backend/.venv/bin/python --version
Python 3.12.12

$ python3 -m unittest discover
Ran 68 tests in 0.551s
OK

$ /Users/fredbook/Code/uCore/backend/.venv/bin/python -m unittest discover
Ran 68 tests in 0.541s
OK

$ git ls-files | grep -E 'DS_Store|__pycache__|\.pyc$|mypy|pytest'
(none)

$ cd /Users/fredbook/Code/uCore
$ backend/.venv/bin/python scripts/validate_extension_manifests.py
Manifest files discovered: 2
Extension manifests parsed: 2
Extension manifest validation passed

$ backend/.venv/bin/python scripts/check_extension_register.py
Extension register matches the packages and the manifest contract
```

Manifest discovery resolves `Code/.udos/extensions/ucore-google/ucore-extension.json`,
a symlink to this repository's manifest, so the validator reads this file.
Adding `UCORE_EXTENSION_MANIFEST_PATHS=/Users/fredbook/Code/uCoreGoo` to the same
command reports `duplicate extension id 'ucore-google'` because the symlink
already supplies it — a discovery artefact, not a manifest defect.

Clean checkout (archive of the committed tree, no generated files):

```text
$ git archive $(git write-tree) | tar -x -C "$(mktemp -d)"
$ ls -A
.gitignore README.md docs package.json pyproject.toml tests ucore-extension.json udos_google
$ find . \( -name '*.pyc' -o -name '.DS_Store' -o -name '__pycache__' -o -name '*.egg-info' \)
(none)
$ python3 -m unittest discover
Ran 68 tests in 0.467s
OK
$ /Users/fredbook/Code/uCore/backend/.venv/bin/python -m unittest discover
Ran 68 tests in 0.426s
OK
```

Packaging metadata (as recorded in round 1; the release version moved to `0.2.1`
in round 2 — see §12):

```text
project.version           = 0.2.0
project.requires-python   = >=3.12
project.dependencies      = ['aiohttp>=3.9']
manifest.version          = 0.2.0
importable packages       = ['tests', 'udos_google']
packaging metadata ok
```

A wheel build was **not** attempted in round 1: no interpreter in the uCore venv
provides `setuptools`, and installing into another project's environment is out of
bounds. That gap is closed in round 2 **without** touching another environment:
`pip wheel` uses PEP 517 build isolation, so the backend is fetched into a
throwaway environment rather than the interpreter's own. The build, install and
out-of-tree import are now verified and recorded in §12.

## 10. Route contract (final)

Thirteen routes, asserted by set equality in
`tests/test_host_registration.py::TestEnabledHostState`.

| Method | Path | Behaviour |
|---|---|---|
| GET | `/api/google/health` | inventory, `status: ok`/`degraded`, reachability only |
| GET | `/api/google/contract` | scopes, models, presets, `ucore_secret_store` ownership |
| GET | `/api/google/oauth/contract` | delegated ownership, PKCE flag, `openid`/`userinfo.email` only |
| POST | `/api/google/oauth/readiness` | `delegated`; 400 if a body carries credentials |
| POST | `/api/google/chat` | simulated echo; `mode=live` → live Gemini or 409 |
| POST | `/api/google/grounded-search` | simulated summary with no citation; 409 for `mode=live` without a key |
| POST | `/api/google/image/generate` | deterministic asset id; 409 for `mode=live` without a key; 400 for an unknown preset |
| POST | `/api/google/code/execute` | `OUTCOME_NOT_EXECUTED` when simulated; 409 for `mode=live` without a key |
| GET | `/api/google/dreambeans/briefing` | `needs_snapshot` with remedy and empty buckets |
| POST | `/api/google/dreambeans/briefing` | deterministic briefing, provenance, receipt metadata; no task writes |
| POST | `/api/google/drive/preview` | read-only collection preview for one explicit account |
| POST | `/api/google/drive/record` | local record only; `remote_state: not_attempted` |
| GET | `/api/google/drive/status` | read-only record store |

## 11. Checkpoint commits

| Checkpoint | Content | Gate |
|---|---|---|
| CP1 | host fixtures + README host section | suite green |
| CP2 | capability inventory, modes, 409/400 mapping, scope correction | suite green |
| CP3 | DreamBeans snapshot synthesis, provenance, receipts | determinism and isolation tests green |
| CP4 | Drive boundary replaced by an account-scoped record store | boundary tests green |
| CP5 | docs, packaging, generated-file removal, clean-checkout proof | clean archive + uCore validators |

Nothing was pushed, no branch or worktree was created, and no file outside this
repository was edited.

## 12. Round 2 — CI receipt gate and two evidenced corrections

### 12.1 Baseline correction

The card opened with a stale snapshot. The checkout was **not** clean `main` at
`14e3df8` with 8 tests:

| Card claimed | Measured before any edit |
|---|---|
| clean `main` at `14e3df8`, two commits ahead of `origin/main` | `main` at `9a4bc8a`; `origin/main` also `9a4bc8a` (no divergence) |
| `14e3df8` is the tip | seven commits carry the round-1 work (`c130902` … `9a4bc8a`) |
| 8 tests pass | `python3 -m unittest discover` → **68 tests, OK** |

All seven commits were preserved: no amend, no rebase, no force-push, no branch,
no worktree.

### 12.2 Why the previous push produced no CI run

This is the whole of the review failure, and it is structural rather than a
defect in the pushed code:

```text
$ gh api repos/fredporter/uCoreGoo/actions/permissions
{"enabled":true,...}                      # Actions is enabled
$ gh api repos/fredporter/uCoreGoo/actions/workflows
{"total_count":0,"workflows":[]}          # but no workflow is defined
$ gh api repos/fredporter/uCoreGoo/actions/runs
total_count 0
```

The repository had **no `.github/` directory at all**, so no run could ever
appear for any commit. Round 2 adds `.github/workflows/ci.yml`: `on: push` to
`main` and `pull_request` to `main`, `permissions: contents: read`, and a
concurrency group keyed on `github.sha` for pushes so a push never cancels a
sibling run (only pull-request runs supersede each other).

One `tests` job runs per Python version (`3.12` — the `requires-python` floor —
and `3.13`):

| Step | Command |
|---|---|
| Reject tracked generated files | `git ls-files \| grep -Ei '(__pycache__\|\.pyc$\|\.DS_Store\|\.egg-info\|(^\|/)dist/)'` must find nothing |
| Byte-compile | `python -m compileall -q udos_google tests` |
| Suite | `python -m unittest discover -v` |
| Build the wheel | `python -m pip wheel . --no-deps -w "$RUNNER_TEMP/dist"` |
| Install and import the wheel | `pip install --no-deps` then `import udos_google` from a directory **outside** the checkout |

**No run URL is claimed for this round.** The delivery order for this round
forbids pushing, so the receipt can only be produced by the next push. What is
claimed instead is that the workflow file parses and that every command in it
was replayed locally (12.4, 12.5).

### 12.3 Two corrections, each proved by a previously failing case

1. **The receipt digest ignored array order.** `snapshot_digest` hashed the raw
   snapshot, so the same Calendar and Mail records delivered in a different
   order quoted a different digest on retry. Measured on the test fixture:

   ```text
   content differs: True
   OLD impl same digest: False
   NEW impl same digest: True
   ```

   `_canonical_snapshot` now orders accounts by `(provider, account, kind)` with
   the canonical entry as a tie-breaker, sorts each `records` list and sorts
   `goals` before hashing. The digest identifies snapshot *content*;
   `build_briefing` output ordering is unchanged, and no uFlow consumer reads the
   digest yet, so nothing on disk changes. Three tests in
   `tests/test_dreambeans.py` pin this: reordered accounts/records give the same
   digest and a byte-identical briefing, goal order is irrelevant, and a changed
   field still changes the digest.

2. **`_failure()` dressed server faults as client faults.** It mapped every
   exception that was not a `ProviderUnavailable` onto **400**
   `invalid_request`. It now maps only `ValueError` to 400, `ProviderUnavailable`
   to 409, and re-raises anything else so aiohttp answers 500:

   ```text
   RuntimeError re-raised -> aiohttp 500
   ValueError -> 400 invalid_request
   ProviderUnavailable -> 409 provider_unconfigured
   ```

   `tests/test_provider_availability.py` covers the mapping directly and over
   HTTP: a patched `async_chat` raising `RuntimeError` yields **500**, the body
   never contains `invalid_request`, and the fault is logged rather than
   swallowed.

### 12.4 Verification log

```text
$ python3 --version
Python 3.15.2
$ python3 -B -m unittest discover
Ran 75 tests in 0.712s
OK
$ /opt/homebrew/bin/python3.12 -B -m unittest discover
Ran 75 tests in 0.469s
OK
$ /tmp/ugoo313/bin/python -B -m unittest discover      # 3.13 + aiohttp 3.14.5
Ran 75 tests in 0.411s
OK
$ python3 -B -m unittest tests.test_host_registration
Ran 10 tests in 0.141s
OK
$ python3 -B -m unittest tests.test_dreambeans
Ran 16 tests in 0.088s
OK
$ python3 -B -m unittest tests.test_drive_boundary
Ran 17 tests in 0.309s
OK
$ python3 -B -m unittest tests.test_provider_availability
Ran 22 tests in 0.132s
OK
$ python3 -B -m unittest tests.test_google_bridge
Ran 10 tests in 0.072s
OK
```

75 = the 68 committed in round 1, plus 3 digest tests, 3 failure-mapping tests
and 1 HTTP 500 test.

The local `python3.13` has no `aiohttp`; its 23 `ModuleNotFoundError` errors are
an interpreter gap, not a code fault, and were resolved by installing `aiohttp`
into a throwaway `/tmp` venv (never another project's environment). CI installs
`aiohttp` in the job, so 3.13 is exercised there.

### 12.5 Clean checkout, generated files and packaging

```text
$ git ls-files | grep -Ei '(__pycache__|\.pyc$|\.DS_Store|\.egg-info|(^|/)dist/)'
(none)
$ find . -name __pycache__ -prune -exec rm -rf {} +
$ git archive $(git write-tree) | tar -x -C "$(mktemp -d)"
$ ls -A       # inside the archive
.github .gitignore README.md docs pyproject.toml tests ucore-extension.json udos_google
$ find . \( -name '*.pyc' -o -name '.DS_Store' -o -name '__pycache__' -o -name '*.egg-info' -o -name build -o -name dist \)
(none)
$ python3 -B -m unittest discover      # inside the archive
Ran 75 tests in 0.567s
OK
```

Packaging, which round 1 left unattempted, is now proved rather than argued:

```text
$ python3 -m pip wheel . --no-deps -w /tmp/ugoowheel
Created wheel for udos-google: filename=udos_google-0.2.1-py3-none-any.whl ...
$ python -m pip install --no-deps /tmp/ugoowheel/udos_google-0.2.1-py3-none-any.whl
$ cd /tmp && python -c "import udos_google; ..."
installed at: /private/tmp/ugoovenv2/lib/python3.15/site-packages/udos_google/__init__.py
schema: dreambeans.briefing/1
version: 0.2.1
```

The wheel carries all ten modules (`udos_google/__init__.py`, `routes.py` and the
eight under `src/`), so no subpackage is dropped. `pip wheel` succeeds without
touching the interpreter's own environment because PEP 517 build isolation
fetches the backend into a temporary environment — the reason round 1 stopped
does not apply. Building in-tree leaves `build/` and `*.egg-info/` behind, so
`build/` was added to `.gitignore` and both were removed before the final run.

Release metadata moved `0.2.0` → `0.2.1` in `pyproject.toml` and
`ucore-extension.json`, and both uCore validators were re-run at the new version:

```text
$ cd /Users/fredbook/Code/uCore && backend/.venv/bin/python scripts/validate_extension_manifests.py
Manifest files discovered: 2
Extension manifests parsed: 2
Extension manifest validation passed
$ cd /Users/fredbook/Code/uCore && backend/.venv/bin/python scripts/check_extension_register.py
Extension register matches the packages and the manifest contract
```

### 12.6 Other changes

- `package.json` was deleted: it declared `main: dist/index.js` (no such file) and
  duplicated the test script `pyproject.toml` already owns. It was the last
  misleading artefact in the tree.
- The uCore-side defects listed in §7 were re-read this round and remain
  accurate; none was touched, because they are uCore's to fix.

### 12.7 Round-2 checkpoints

| Checkpoint | Content | Gate |
|---|---|---|
| CP6 | `.github/workflows/ci.yml`, `build/` in `.gitignore`, README CI section | YAML parses; every workflow command replayed green |
| CP7 | content-addressed DreamBeans digest, honest `_failure` mapping, 7 new tests | 3.12/3.13/3.15 suites green |
| CP8 | §12, version `0.2.1`, `package.json` removal, clean-archive and packaging evidence | clean archive + uCore validators + wheel import |

No branch and no worktree were created, nothing was pushed, no PR was opened, and
no file outside this repository was edited.

