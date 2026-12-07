# {{PROJECT_NAME}} engineering documentation

This directory is a copyable engineering docset for one Python backend and an optional browser UI. It separates portable rules from the reference stack and optional profiles. It contains requirements and templates, not claims that a future project has already implemented them.

## Quick start

**Human quick start:** Clone or pull this boilerplate somewhere outside your new project, in a directory named `docs-boilerplate/`. Do not put that original Git checkout inside the new project or mix the two repositories' histories. Record its full reviewed commit, then export only tracked docset files into the product; never recursively copy the checkout or its `.git` metadata. From a repository whose root is the docset, run:

```sh
master_commit="$(git -C <master-checkout> rev-parse HEAD)"
mkdir -p <new-project>/docs-boilerplate
git -C <master-checkout> archive --format=tar "$master_commit" -- . | tar -xf - -C <new-project>/docs-boilerplate
```

If the docset occupies a repository subdirectory, archive that subdirectory's tree into `docs-boilerplate/` instead. Record `$master_commit` as boilerplate provenance in the product's `docs/DECISIONS.md`. Before committing, compare the export with the tracked docset inventory, require no nested `.git` file/directory, and verify that a fresh clone of the product materializes the complete snapshot.

Then tell your AI-coding agent or harness:

```text
Boilerplate the project based on the docs-boilerplate/ docset. Start from the directives in `docs-boilerplate/README.md`, follow its workflow one step at a time without loading or applying the whole docset up front, and ask me to select project name, settings and optional features whenever you need my decisions.
```

## Use the docset incrementally

The docset is an **instruction set and just-in-time reference**, not a prompt to load wholesale or a list of features to implement immediately. Start with this README, the human's requested deliverable, and the smallest first-operation brief. Follow the numbered workflow in order. At each step, read only the manifest entries and linked documents needed for that step and the already-selected capabilities.

Do not load every document into the harness context at bootstrap, and do not open optional-feature documents before their feature is selected. Introduce architecture, persistence, browser, broker, integration, deployment, and release-evidence detail only when the workflow reaches the corresponding design or implementation decision. Build one small vertical slice before expanding outward. Later documents and cautions qualify that work; they are not reasons to broaden the first slice.

For [REVIEW-CHECKLIST.md#known-unresolved-limitations](REVIEW-CHECKLIST.md#known-unresolved-limitations), first scan the finding IDs and affected profiles, then read only rows applicable to the current capability or target environment. Carry those applicable risks forward at the step where they matter. Never front-load unrelated findings, and never discard an applicable caution merely to keep a step small.

## Reference stack

- Python 3.13 or newer, asyncio, type hints, Ruff, pytest, and pytest-asyncio.
- One Python backend deployable; aiohttp when its HTTP/WebSocket listener or async HTTP clients are enabled.
- PostgreSQL through asyncpg and versioned plain-SQL migrations when selected.
- Linux, systemd, one backend virtualenv, and journald.
- nginx for the public HTTPS site when `browser_ui` is enabled.
- Optional RabbitMQ/aio-pika, Qdrant, external AI APIs, supervised in-process workers, token-only Telegram bots through the aiohttp HTTP Bot API, Telethon 1.x user/MTProto identities, protected diagnostics, and upstream-schema profiles.
- Canonical unprivileged local development uses an exact development lock and synthetic config; selected real external dependencies use the declared rootless Docker + Compose v2 disposable profile, never the production installer.

The optional browser UI supports plain HTML/CSS/JavaScript, an explicitly selected framework, static-no-build, or bundled static output. Its default is `browser_ui.mode=static-no-build` with {{FRONTEND_FRAMEWORK}} set to plain HTML/CSS/JavaScript without a framework. npm and other package-manager commands are dormant unless bundled mode explicitly needs them.

The backend always owns its selected HTTP API, WebSockets, browser sessions, database migrations, and install/update lifecycle. When `browser_ui=true`, the same backend deployment publishes checked-in `frontend/public` or generated `frontend/dist` files into {{FRONTEND_DOCUMENT_ROOT}} for nginx. No additional runtime process is created for the UI.

## Document map

Always keep these core documents:

| Document | Owns |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System boundaries, components, data flow, concurrency, and deployment topology |
| [BACKEND.md](BACKEND.md) | Python service structure, runtime behavior, dependencies, persistence, workers, and operator tools |
| [CONTRACTS.md](CONTRACTS.md) | Versioning, configuration semantics, logs, errors, HTTP/WebSocket APIs, and protocol artifacts |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Authoritative install/update algorithm, host files, secrets, systemd, nginx, validation, rollback, and restart rules |
| [SECURITY.md](SECURITY.md) | Secret classification, authentication, authorization, transport security, and privilege boundaries |
| [DOCUMENTATION.md](DOCUMENTATION.md) | Public developer-facing API documentation and lint requirements |
| [TESTING.md](TESTING.md) | Test layers, failure injection, host validation, and completion evidence |
| [REVIEW-CHECKLIST.md](REVIEW-CHECKLIST.md) | Pre-ship engineering review |
| [DECISIONS.md](DECISIONS.md) | Append-only project decisions and supersession history |

Include or retain these documents when their features are selected:

| Feature | Document |
| --- | --- |
| Browser UI (`browser_ui`) | [FRONTEND.md](FRONTEND.md) |
| PostgreSQL | [DATABASE-SETUP.md](DATABASE-SETUP.md) |
| RabbitMQ | [RABBITMQ.md](RABBITMQ.md) |
| Any AI, vector-store, diagnostics, or upstream-schema profile | [INTEGRATIONS.md](INTEGRATIONS.md) |
| Telegram bot or user identity | [OPTIONAL-TELEGRAM.md](OPTIONAL-TELEGRAM.md) |

[boilerplate.toml](boilerplate.toml) is the authoritative registry of typed placeholders, feature options, topology constraints, conditional requirements, section/fragment/row guards, and frontend/auth modes. It contains no real configuration values or secrets. Core documents remain in the master for all profiles; instantiated copies prune their feature-guarded sections and inactive examples rather than retaining a list of disabled capabilities as if they were active.

## Instantiate for a new project

Work on a copy, never by editing the reusable master into a one-project state. Do not put passwords, tokens, private keys, session strings, or credential-store contents in selected-values files, the manifest, or documentation.

### Mandatory AI-coding agent and harness entry point

When a human asks for a new project based on `docs-boilerplate/`, follow these directives **in addition to** the numbered workflow below. They apply to the initial instantiation and throughout subsequent development.

- **Keep the boilerplate and the product separate.** Leave `docs-boilerplate/` intact as the reusable source of development directives, reference rules, and decisions. Do not turn that directory into the project's own documentation, prune it in place, or treat its examples as evidence of product behavior.
- **Create the product README from scratch.** Write a new project-specific `README.md` in the project root. It describes the actual product, its implemented capabilities, and its real setup/use/test commands. Never copy, rename, append to, or mix it with `docs-boilerplate/README.md`.
- **Create product documentation under `docs/`.** Build only the documentation the selected project needs, deriving applicable requirements from this docset and rendering/pruning them into `docs/`. Do not copy the entire boilerplate indiscriminately or place the product's canonical docs inside `docs-boilerplate/`. Keep unresolved product choices visible rather than filling them with irrelevant template material. Record project decisions in `docs/DECISIONS.md`.
- **Keep using the boilerplate after bootstrap.** Consult `docs-boilerplate/` actively during design, implementation, review, deployment, and later feature changes. Propagate applicable rules and changes into the product code and `docs/`; record deliberate deviations in `docs/DECISIONS.md` instead of silently ignoring the reference. The presence of the boilerplate alone does not satisfy this directive.
- **Carry known limitations forward without front-loading them.** At each design, implementation, review, or release step, scan [REVIEW-CHECKLIST.md#known-unresolved-limitations](REVIEW-CHECKLIST.md#known-unresolved-limitations) by affected profile and read the applicable rows. Propagate each applicable unresolved item into the product's `docs/DECISIONS.md` and release-evidence matrix as an open risk or `blocked(decision/owner)` when that capability is introduced. Never describe those limitations as fixed merely because surrounding contracts improved; record a genuine non-applicability reason when the affected capability is absent.
- **Ask the human for project decisions interactively.** Before implementation, request the required settings, deliverable type, first product operation, capabilities, process layout, and optional features that matter to this project. Explain each choice and its tradeoffs in plain language, provide a recommended default where one exists, and ask only for inputs used by the selected profile. Record the answers in typed selected values and the product docs. Do not silently enable optional features or treat every registry default as an informed human choice. If a decision blocks progress and the harness cannot obtain it, stop at that decision with an explicit question rather than guessing.
- **Make RabbitMQ a clear human choice and handoff.** If RabbitMQ is proposed, explain whether the product needs durable commands/events (the recommended `command_event` default) or true bounded RPC, and ask the human to choose per service. Production assumes an **existing RabbitMQ cluster**: produce the human-facing user/vhost/permission access request required by [RABBITMQ.md](RABBITMQ.md), rather than installing another cluster or asking for its administrator credentials.

The resulting documentation layout is:

| Path | Purpose |
| --- | --- |
| `README.md` | New, concise, product-specific entry point written from scratch |
| `docs/` | Canonical instantiated architecture, contracts, decisions, operations, and selected feature guidance |
| `docs-boilerplate/` | Preserved reusable directives and reference; not the product's canonical documentation |

1. **Identify the requested deliverable.** A documentation-only request ends with a validated instantiated docset and explicit open decisions; it does not imply that product code or deployment exists. A request to implement a service also requires the first-product-operation brief and working vertical slice below. Do not stop at prose, and do not build an HTTP server merely to satisfy a checklist when the requested operation is a headless job or CLI.
2. **Select backend capabilities.** Exactly one backend deployable always exists, including for a headless job. Configure it through one `[backend]` block. Select `service_kind=long_running` or `one_shot`; one-shot also requires a manual/timer/path trigger, literal argv, an occurrence allocator and durable receipt owner. Record the occurrence-key scheme, timer calendar/time-zone and catch-up or path-event/coalescing policy where applicable. Retries retain the occurrence and logical-effect IDs and receive a fresh attempt ID. Resolve omitted-option defaults before validation: `one_shot` requires explicit `http=false`, `browser_ui=false`, and `websockets=false`; a persistent-listener combination is an error, never silently repaired. A UI may coexist with `native_bearer` only when that UI has no WebSocket client/route; browser socket workflows require `browser_cookie`. `http` selects its only HTTP listener; `browser_ui` requires HTTP and selects static UI plus `browser_ui.session_mode=opaque|signed`; `websockets` attaches to backend HTTP with explicit `websockets.client_mode=browser_cookie|native_bearer`. Telegram mode selects HTTP Bot API for bots or MTProto/Telethon for users. Bot collection is update-only with visible 24-hour retention and week-scale ID-reset gaps; arbitrary historical backfill requires user-mode history-capable credentials and authorized peer access. Choose every feature and option before values and record the resolved dependency/credential/listener/unit/route/file-owner inventory. Reject unsupported combinations using `instantiation_validation`, not by silently enabling another feature.
3. **Write typed selected values.** Use the TOML shape declared by `instantiation.selected_values_format`. Put only `source=entered` values in `[project]` or `[backend.values]`; switches belong in `[features]`, mode/auth choices in `[feature_options.<name>]`, and service-kind/trigger settings in the single `[backend]` block. Omitted switches/options inherit their registry defaults. Compute `source=derived` fields rather than entering them. For example, this is a complete static-no-build UI selection without PostgreSQL or WS:

   ```toml
   [project]
   PROJECT_NAME = "Example Project"
   PROJECT_SLUG = "example-project"
   REPOSITORY_URL = "https://git.example.invalid/example/example-app.git"

   [features]
   http = true
   browser_ui = true
   websockets = false
   database = false

   [feature_options.browser_ui]
   mode = "static-no-build"
   session_mode = "opaque"

   [backend]
   service_kind = "long_running"

   [backend.values]
   SERVICE_NAME = "example-app"
   SERVICE_DESCRIPTION = "Example application backend"
   DOMAIN = "app.example.invalid"
   TLS_FULLCHAIN_FILE = "/etc/letsencrypt/live/app.example.invalid/fullchain.pem"
   TLS_PRIVATE_KEY_FILE = "/etc/letsencrypt/live/app.example.invalid/privkey.pem"
   ```

   This derives `example_app` for {{PACKAGE_NAME}} and `EXAMPLE_APP` for {{ENV_PREFIX}} from `SERVICE_NAME`, never from the shared project slug. Defaults supply the remaining active values. {{PROJECT_NAME}} and {{PROJECT_SLUG}} are project-scoped; service identity and release scope belong to the one backend.
4. **Validate the selected profile before rendering or prompting.** Evaluate `required_when`, option constraints, `empty_meaning`, `source`, `kind`, `pattern`, `range`, and `format`. Apply defaults and derivations, then validate the complete service-kind/listener/client combination before pruning: one-shot persistent listeners are field-specific errors even when inherited from defaults, and native-bearer UI mode must have no browser WebSocket route. Validate all derived values and host collisions. Blank means missing unless the field explicitly assigns another meaning. Browser UI requires a domain and both externally managed certificate paths; enabled AI requires URL/model/token kind plus a per-flow outbound-field registry and defaults to inference-only; user-mode Telegram requires a decimal API ID and API hash/session kinds; workers require job name/label. PostgreSQL TLS follows `database.tls`; when enabled, certificate verification defaults to disabled and requires no CA input. Disabled features require none of their inputs. Report each error as backend, field, condition, and expected format. A zero-placeholder scan cannot make an invalid profile valid.
5. **Apply destination and host validation.** Validate names, Python identifiers, the backend listener, DNS/IPv4 endpoint hosts, URLs, paths, secret kinds, and cross-field invariants using `host_validation`. Expand the complete normalized/canonical managed-path inventory before reading an existing credential, prompting, or writing; equal DB/broker secret suffixes under the backend must fail preflight without host access or mutation. The reference has no intentional credential aliases; any instantiated exception needs an explicit `host_validation.intentional_secret_aliases` entry with identical owner, readers, writer, generation, and lifecycle. Apply destination-specific systemd/nginx/INI rules. Require commands to be literal argv arrays with an executable, working directory, and effective backend-deployer identity. Reject control characters, unsupported specifiers, unsafe/reserved identifiers, path escapes, duplicate managed paths, and unintended shared identities before prompts or mutation.
6. **Prune into `docs/` before substitution.** Select the union of feature documents, apply every applicable `section_guards`, `fragment_guards`, and `row_guards` predicate, omit `instantiation.master_only_sections`, remove omitted-document links and inactive examples, and keep only the selected frontend/Telegram/integration/auth modes. Split or guard every conditional table, row set, list, and example explicitly; never fill dormant values merely to pass a token scan or delete a mixed table containing required core rows. Write the selected output beneath the project-root `docs/`, leaving `docs-boilerplate/` unchanged. WebSockets alone never retains `FRONTEND.md`; bot-only Telegram retains no Telethon, API ID/hash, or user-login/session instructions; diagnostics-only and upstream-schema-only profiles retain no AI/vector credentials. Product testing retains only the resolved profile; alternative-profile renderer conformance belongs to this master README/TOML and the explicitly master-only TESTING and REVIEW-CHECKLIST sections.
7. **Render and inspect.** Replace exact double-braced uppercase tokens registered in the manifest with validated values in the `docs/` output. Do not run an unreviewed global regex replacement. Keep the backend root `VERSION`, initialized as specified in the local quickstart and consumed dynamically by package metadata; definition-only contract packages keep their own versions. Do not substitute version numbers into prose. Replace architecture prompts with the actual component model, write the product root `README.md` from scratch, record choices/deviations in `docs/DECISIONS.md`, and visibly retain unresolved choices rather than presenting aspirations as built behavior.
8. **Verify the selected deliverable.** Check that the root README is product-specific, canonical docs are under `docs/`, and `docs-boilerplate/` remains available and unmodified. Check relative links, unresolved placeholders, inactive values, stale source names, secret leakage, public API documentation, canonical backend fixtures, and applicable verification in `TESTING.md`. Record evidence separately for local, staging, and production; an unrun or inapplicable gate is not a passed gate. List unresolved decisions that block the next requested step and their owner.
   For the selected first operation, record a shared replacement’s base-revision policy and a durable effect’s replay sources, tombstone lifetime, result expiry and restore behavior wherever they apply. Verify stale edits and late retries through the product boundary.

### Canonical backend fixtures

Validate at least these selections before using the generator. Ports below are the registry defaults; routes without a leading public origin remain loopback-only. A browser session key/store is present only when that authentication model is selected.

| Fixture | Required selection | Listeners and routes | Unit/dependencies | Credentials and exclusions |
| --- | --- | --- | --- | --- |
| Headless one-shot | `http=false`, `browser_ui=false`, `websockets=false`, `database=false`, `workers=true`, `service_kind=one_shot`, `trigger=manual`; nonempty job name/label and literal invocation argv | No status socket, HTTP route, or nginx site; manual trigger with an operator-scoped key per independent run and the original key on retry | `{{APP_UNIT_NAME}}` as `Type=oneshot`; core Python plus selected job dependencies; durable receipt owner; empty-receipt initial install reports `installed, awaiting first run` and selection of a new release without its own receipt reports `updated, awaiting first run` | No DB, TLS, browser, AI, broker, or Telegram secret; installation/update verification never runs a customer operation for health |
| API-only | `http=true`, `browser_ui=false`, `websockets=false`, `database=false` | Backend `127.0.0.1:8080`: `/health`, `/version`, `{{API_PREFIX}}/`; no managed public site | One backend service unit plus companion status socket; backend aiohttp; no frontend/npm dependency | No domain/TLS/browser/DB prompts or secrets |
| Native-WS API | `http=true`, `browser_ui=false`, `websockets=true`, `websockets.client_mode=native_bearer`, `database=false` | Backend health/version/API/`{{WS_PATH}}`; native bearer handshake may omit Origin; browser handshake denied | One backend service unit plus companion status socket; aiohttp; no frontend/npm dependency | `{{WS_AUTH_TOKEN_KIND}}` only; no `PUBLIC_BASE_URL`, domain/TLS/browser/DB prompt or secret |
| Static UI + WS + DB | Manifest defaults: `http=true`, `browser_ui=true`, `websockets=true`, `database=true`, `browser_ui.mode=static-no-build`, `browser_ui.session_mode=opaque`, `websockets.client_mode=browser_cookie`, `database.tls=false` | Backend `127.0.0.1:8080` health/version/API/WS; nginx 80/443 serves `frontend/public` and proxies to that backend | One backend service unit plus companion status socket; one virtualenv; backend aiohttp/asyncpg; no frontend build tools | Domain/TLS inputs, backend DB credential/migrations, and opaque session records; no signing key or migration-only credential in single-owner mode |
| Bundled UI | `http=true`, `browser_ui=true`, `websockets=false`, `database=false`, `browser_ui.mode=bundled`, `browser_ui.session_mode=opaque` | Backend `127.0.0.1:8080`: health/version/API; nginx 80/443 serves generated static output and proxies to that backend | One backend service unit plus companion status socket; one virtualenv; backend aiohttp plus selected frontend build tools | Domain/TLS inputs and opaque session records only; no signing key or DB migration |

The bundled fixture explicitly enters `FRONTEND_PACKAGE_MANAGER="npm"`, `FRONTEND_INSTALL_COMMAND=["npm", "ci"]`, `FRONTEND_BUILD_COMMAND=["npm", "run", "build"]`, and `FRONTEND_DEV_COMMAND=["npm", "run", "dev"]` as reviewed examples. None is a manifest default; static-no-build never prompts for or executes them.

These are **master-only conformance fixtures**, not obligations inherited by a generated product. `master_conformance` in `boilerplate.toml` records the expected documents and required/forbidden artifact dimensions. The master conformance run also records the exact retained sections and assertions, active/dormant tokens, dependencies, service units, status-socket units, trigger units, listeners/routes, credential kinds, and host paths and diffs them against the reviewed resolved inventory. A product receives only its own resolved inventory and applicable evidence lanes; it neither builds a generic renderer nor tests omitted alternatives.

### Integration-mode render fixtures

Within an otherwise valid project/backend selection, this **bot-only headless** input:

```toml
[features]
http = false
browser_ui = false
websockets = false
database = false
telegram = true

[feature_options.telegram]
mode = "bot"
collection = false
persistence = "none"
operator_requests = false

[backend]

[backend.values]
SERVICE_NAME = "example-app"
SERVICE_DESCRIPTION = "Example Telegram bot"
```

renders one backend Telegram bot deployable, a hash-locked aiohttp HTTP Bot API adapter, `OPTIONAL-TELEGRAM.md` sections 1/3/4/10, `{{TELEGRAM_BOT_TOKEN_KIND}}`, and applicable numeric allowed-user configuration. It omits Telethon, `FRONTEND.md`, `DATABASE-SETUP.md`, `INTEGRATIONS.md`, and `RABBITMQ.md`; prunes user-login section 2, collection sections 5–8, and operator-request section 9; and has no listener, API ID/hash, user session, AI/vector credential, collector, or SQL migration. Its product acceptance path constructs the real locked bot adapter against a strict local HTTP fake, then exercises one permitted fake bot command and one rejected actor; authenticated Telegram staging is separate evidence.

This **vector-only read-only remote** input:

```toml
[features]
http = false
browser_ui = false
websockets = false
database = false
vector_store = true

[feature_options.vector_store]
access = "read_only"
auth = "api_key"

[backend]

[backend.values]
SERVICE_NAME = "example-app"
SERVICE_DESCRIPTION = "Example vector reader"
QDRANT_URL = "https://qdrant.example.invalid"
```

renders qdrant-client, collection `example_app_items` for the example backend, `INTEGRATIONS.md` sections 2/4/7, and one `{{QDRANT_API_KEY_KIND}}` secret owned by `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` with mode `0640`. It has no AI URL/model/token, Telegram login/session, SQL migration, diagnostics capture, upstream schema mirror, or HTTP listener. Its acceptance path exercises the configured URL scheme, authenticated read/search, replacement-key validation, backend restart/health, and old-key revocation; HTTPS uses disabled certificate verification by default. An unauthenticated non-loopback selection is rejected before rendering; either authenticated HTTP or authenticated HTTPS is accepted without rewriting its scheme.

An AI selection defaults to `[feature_options.ai] action_mode="inference_only"` and requires its approved outbound-field registry; it renders no action-proposal subsection or model-driven executor. `action_mode="proposed_actions"` retains the closed action registry and independent acting-user/resource authority policy. Both modes test that excluded fields never enter the serialized provider request and schema-valid unauthorized output causes no state change.

## Canonical local development quickstart

The supported first development path is an **unprivileged Linux checkout**, not the production installer. It needs no sudo, systemd/nginx installation, `/etc` configuration, production virtualenv, host account, or real credential. Python 3.13+ is the declared prerequisite; choose a discovered qualifying absolute interpreter instead of assuming an old `python3` is sufficient. Production host behavior remains a separate CI lane specified in [TESTING.md](TESTING.md).

The backend root `VERSION` starts with `0.1.0`, unless a recorded initial-stability decision chooses another valid SemVer such as `1.0.0`. Each definition-only contract package has its own `VERSION`. `pyproject.toml` obtains the backend dynamic version from the root file rather than keeping a second literal current version. A later version bump follows [CONTRACTS.md](CONTRACTS.md); setup commands never auto-increment it.

The instantiated repository provides:

- `requirements-dev.lock`: the exact complete production/development/test/build distribution set and hashes for the selected local Python/platform profile, including pytest, pytest-asyncio, Ruff, and wheel-build tooling. Production uses the backend `requirements.lock`.
- `config.development.ini`: committed synthetic non-secret settings using checkout-local state/listeners, not `{{CONFIG_DIR}}`. `scripts/dev.py init` creates ignored `.local/` mode `0700`, copies it without clobbering to `.local/config.ini`, and creates any needed synthetic secret files beneath `.local/secrets/` with owner-only permissions. `.venv/` and `.local/` are gitignored; no real secret enters either example config or the repository.
- `scripts/dev.py contracts sync`: for selected protocol packages, unprivileged standard-library provisioning materializes the exact mapped immutable sources, verifies version/whole-tree digest/containment, and populates gitignored `src/{{PACKAGE_NAME}}/_contracts/` before editable install, tests, startup, or packaging. It is a no-op only with no selected contracts or intact matching trees; missing/malformed required contracts fail plainly.
- `compose.development.yaml` plus `scripts/dev.py dependencies up|down`: for selected real external dependencies, a rootless Docker + Compose v2 local-only profile starts only those services with digest-pinned images, per-checkout namespaces, loopback-assigned ports, and disposable volumes. The script writes discovered non-secret endpoints to `.local/dependencies.json` and synthetic credentials through protected files, never command arguments/logs. It never starts an unselected dependency or mutates production. Real provider/Telegram credentials are not fabricated; their hermetic tests use explicit fakes and external gates remain separately labelled.
- An instantiated first-operation CLI/API invocation and `tests/acceptance/test_first_operation.py` covering both the operation and its meaningful failure. Replace the angle-bracket example below with the actual selected boundary and typed arguments; a headless brief uses its real job/CLI and invents no HTTP server.

From a clean clone as the non-admin developer, run exactly this sequence after adapting `python3.13` to the selected qualifying interpreter:

```sh
git clone <reviewed-repository-url> <checkout>
cd <checkout>
python3.13 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
.venv/bin/python scripts/dev.py init
.venv/bin/python scripts/dev.py contracts sync
.venv/bin/python -m pip install --no-deps --no-build-isolation --no-index -e .
.venv/bin/python scripts/dev.py dependencies up
.venv/bin/python -m ruff check .
.venv/bin/python -m pytest
.venv/bin/python -m {{PACKAGE_NAME}} --config .local/config.ini --check
.venv/bin/python -m {{PACKAGE_NAME}} --config .local/config.ini <first-operation> <typed-arguments>
.venv/bin/python -m pytest tests/acceptance/test_first_operation.py
.venv/bin/python scripts/dev.py dependencies down
```

> **Cautions — final review #5 (unresolved):**
> - **N01/R1-43:** for a DB-backed daemon/HTTP operation this chain has no explicit owner for consuming `.local/dependencies.json`, migrating a fresh volume, starting and awaiting the real backend, or bounded teardown. The first public request can therefore have no server or tables even when pytest passes through fixtures. Until that runner is specified, keep the clean first-operation gate blocked; verify the real operation before pytest with a separate client and independent durable read, then repeat on a second checkout with different ports. A headless CLI does not acquire unused daemon steps.
> - **A15:** editable installation imports from the checkout, so removing checkout access afterward does not prove isolated wheel provenance. Keep this development lane editable, but add a separate fresh **non-editable wheel** install and verify module/resource origins with source and vendor access removed.
> - **N12:** the initial `0.1.0` does not validate prerelease packaging. Resolve the SemVer/Python-metadata intersection or mapping before using a backend prerelease.

When contracts are selected, the clean-clone lane uses at least one actual external immutable contract source, runs `contracts sync` before editable installation, and verifies the installed package from a neutral directory after checkout access is removed. Also test a valid strict descendant, rejection of the vendor root itself/ancestors/escapes/symlinks, and conflicts with every reserved tree.

`dependencies up|down` is a successful no-op only when the selected slice has no real local dependencies; it never treats a fake as passing a real-dependency integration gate. The `up` command must be bounded and leave no dependency outside `.local` and its named disposable container scope; `down` removes that scope and its disposable volumes. An unavailable required local dependency fails plainly and does not trigger the production installer or weaken a test.

The first-slice CI job starts with an empty checkout/virtualenv, no host config/secrets, and a clean environment, then performs these commands and asserts the real operation's durable/external outcome plus its failure case. A distinct `linux-host` job builds the actual package and runs the actual `install`/`update` entry points against disposable real systemd/nginx host resources, including first start/restart and recovery. The mapping from every product acceptance row to these or selected dependency/browser lanes is authoritative in [TESTING.md](TESTING.md).

## Documentation ownership and change rules

- **Architecture explains why and where; contracts explain observable behavior; deployment explains host mutation.** Do not repeat a rule in several places with different values.
- `DEPLOYMENT.md` is authoritative for host paths, owners, modes, install/update ordering, live config safety, systemd, and nginx. Other documents link to it.
- `SECURITY.md` is authoritative for secret classification and identity policy. `DEPLOYMENT.md` may present the complete provisioning matrix, but the two must agree.
- `CONTRACTS.md` is authoritative for wire/API behavior. Typed models and schemas implement that contract rather than redefine it independently.
- Public Python APIs follow `DOCUMENTATION.md`, which also owns the sole Ruff lint block. Ruff detects missing Python docstrings within its static coverage; separate semantic review covers deliberate exports, data-field units/defaults, schemas, repositories, and CLI behavior.
- No line length is prescribed or lint-checked. Ruff E501/W505 and equivalent rules from other linters remain disabled; long code lines and strings need no cosmetic wrapping.
- Mark content as **core**, **reference stack**, or **optional**. Mark design status as proposed, active, deferred, or superseded. A proposal must not read like a production status claim.
- Update docs in the same change as behavior. Add a new decision entry when a significant choice changes, with a `Supersedes` link in the new entry; released old entries remain immutable.
- Examples use neutral reserved names and addresses. Timeouts, ports, TTLs, and cadence values are defaults or examples, not universal truths.

## Minimum completion gates

For a **documentation-only** deliverable, verify:

- A new product-specific root `README.md` and only the applicable canonical docs under `docs/` exist; `docs-boilerplate/` is preserved as an ongoing reference rather than edited into or mixed with the product docs. Human selections and open decisions are recorded.
- Selected values and feature options parse and validate before rendering; every token is resolved intentionally and every manifest entry is used or intentionally dormant.
- For **master conformance only**, headless one-shot, API-only, native-WS API, static UI, bundled UI, bot-only, vector-only, AI inference-only/proposed-actions, diagnostics-only, upstream-schema-only, RabbitMQ command-event/RPC, and both static frontend-mode fixtures have exact applicable artifacts and no disabled-feature prompts, imports, secrets, migrations, or extra units. A product documents and tests only its resolved profile.
- Optional features are internally consistent across architecture, dependencies, config, secrets, migrations, host units, and tests; command/event-only RabbitMQ has no RPC artifacts/tests, bot-only Telegram locks its HTTP Bot API adapter without Telethon, and user-mode Telegram metadata alone enforces `telethon>=1,<2` with an exact tested 1.x lock. Selected RabbitMQ includes the human-facing existing-production-cluster user/vhost/permission request and runtime allow/deny verification runbook. Each documented gate is marked applicable or not applicable with a reason.
- Open product/implementation decisions are explicit; documentation is not represented as working code or deployment evidence.

For a **product implementation** deliverable, additionally verify:

- The first-product-operation brief identifies actor, permitted operation, inputs, successful result/state change, one meaningful failure, and the first acceptance test. One real vertical slice performs that operation and its failing-case test passes; a headless brief uses its real job/CLI rather than a gratuitous HTTP endpoint.
- A clean non-admin checkout follows the canonical local quickstart with its initial `VERSION` source, exact hash-locked development dependencies, synthetic config, selected disposable dependencies, real first operation, and failure case. A separate `linux-host` CI lane runs the actual packaging/install/update/systemd/nginx entry points rather than substituting local mocks.
- The Python baseline is 3.13+ everywhere, and non-default interpreter selection is documented through bootstrap, update re-exec, virtualenv, hooks, and unit executables.
- Install/update safety includes distinct runtime/deployer/root identities, typed root-owned helper policy/templates, fresh-host bootstrap with pre-created locks, runtime-negative permission tests, immutable versioned releases, generation-bound release/config/credential boot selections validated under the actual runtime UID after unselected publication and before canonical/boot switches, contracts before offline locked wheel builds, final inventory sealing after installed-wheel verification, deployment and grant locking, final-basename service/socket verification, explicit real directory/socket modes, tri-state baseline-aware nginx recovery, and durable staged/active/last-healthy state where deployment is in scope. Deferred updates preserve boot-visible references and enablement; interrupted restarts cannot mix release/config/credential generations; no-op reruns create no transaction/fetch writes. Full secret-path uniqueness and post-lock generation revalidation precede writes; each credential kind has fresh-runtime activation and external-revocation evidence.
- A long-running backend passes local liveness/readiness plus exact PID/instance/artifact checks through its inherited-FD status socket; public nginx success cannot clear direct-backend activation debt. One-shot installation verifies the published generation under the runtime UID before selecting the unit or trigger. With no receipt for that selection, report `installed, awaiting first run` on first install or `updated, awaiting first run` on update. An intact rerun preserves that outcome with zero writes or business calls. Only an actual matching receipt supplies business evidence. Contract constraints/source revisions/whole vendor trees verify deterministically, and first/current/prior/missing bundled assets retain their exact status/cache/content/MIME behavior through nginx.
- Credential-specific rotation proves the actual external mechanism: PostgreSQL uses a single-verifier cutover with closed pools and explicit old/new recovery, never password overlap. Signed browser sessions use a root-owned monotonic retirement ledger outside activation generations; rollback or backup restoration cannot revive a retired `kid`, allowed-key sessions remain usable, and opaque mode has no keyring or ledger.
- Browser/API/WS behavior covers non-JSON intermediary failures, navigation-only SPA fallback, sanitized trusted client identity, bounded revision-safe streams, and copied-session revocation deadlines. AI outbound fields and every proposed action have independent authority boundaries where selected.
- Selected persistence/async work preserves old-version compatibility and migration ledger integrity, source progress and per-record outcomes, durable request status, accepted queue backlog, and ordered desired state under the failure-injection scenarios in [TESTING.md](TESTING.md). Telegram bot profiles additionally expose pending-update expiry and sequence-reset gaps, use epoch-aware deduplication without confirming lower IDs through stale offsets, and promise no user-only history backfill.
- Every public developer-facing API has semantic documentation of inputs, outputs, errors, lifecycle, and side effects as applicable. Tests exercise real behavior and failure paths, not only imports or successful responses.
- Local, staging, and production evidence is labelled with exact commands and environment. HTTP health/version, browser, database, broker, Telegram, and host gates apply only when selected/in scope; unverified behavior and blockers are stated plainly.
