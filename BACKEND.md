# {{SERVICE_NAME}} backend specification

> **Reference stack:** Python 3.13+, asyncio, aiohttp when HTTP is needed, asyncpg when PostgreSQL is needed, systemd on Linux. Optional profiles must remain removable. Host provisioning is authoritative in [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Repository layout

The repository contains one backend, optional browser UI, and optional shared protocol definitions:

```text
{{PROJECT_SLUG}}/
├── README.md
├── VERSION                 # backend runtime source; starts 0.1.0 unless initial stability is decided otherwise
├── pyproject.toml          # dynamic version reads VERSION; Telegram bounds when selected
├── requirements.lock       # exact backend production distributions and hashes
├── requirements-dev.lock   # complete exact local/test/build distributions and hashes
├── config.development.ini  # synthetic non-secret local defaults; no production host paths
├── compose.development.yaml # selected disposable local dependencies only, with digest-pinned images
├── scripts/dev.py          # local init/dependency lifecycle; never invokes production install/update
├── install                 # executable LF backend-deployer wrapper; selects Python 3.13+
├── install.py              # thin stdlib-only provisioning entrypoint
├── update                  # executable LF backend-deployer wrapper; selects Python 3.13+
├── update.py               # durable target + re-exec + staged-release reconcile
├── dbmigration.py          # only when versioned PostgreSQL migrations are enabled
├── {{APP_UNIT_NAME}}       # canonical backend systemd template
├── config.example.ini      # complete non-secret configuration reference
├── contracts.toml          # only when versioned protocol packages are consumed
├── sql/                    # NNNN_description.sql, when enabled
├── scripts/                # explicit operator-run tools, not service tasks
├── src/{{PACKAGE_NAME}}/
│   ├── __main__.py         # CLI, --check, signal-aware runner
│   ├── service.py          # composition and lifecycle
│   ├── runtime/            # config, secrets, logging, app, runner, provision
│   ├── db.py               # optional pool, transient classification, queries
│   ├── http.py             # optional aiohttp surface
│   ├── broker.py           # optional integration-specific dispatch only
│   ├── _contracts/         # gitignored, digest-verified contract sources included in the wheel
│   └── jobs/               # optional base, manager, registry, descriptors
├── frontend/               # optional browser source and selected static output
├── nginx/                  # canonical site template when browser_ui is selected
└── tests/
```

The backend has one `VERSION`, release lock, release state, virtualenv, INI, unit, and deployment principal. Service directory names are hyphenated; import packages use underscores. Definition-only contract packages keep their own versions without creating runtime units.

Wrappers are executable in git (`100755`) and LF-only. On filesystems where executable mode is not tracked, set the git index bit explicitly and verify it. Provisioning imports must work under the selected Python 3.13+ bootstrap interpreter before a virtualenv or third-party packages exist.

## 2. Python and dependency policy

`pyproject.toml` declares `requires-python = ">=3.13"`. Its Ruff lint configuration is copied exactly from the single authoritative block in [DOCUMENTATION.md](DOCUMENTATION.md), including `extend-select = ["D"]`, Google pydocstyle, and disabled E501/W505. Additional correctness rules are reviewed in that one block rather than introduced through a divergent backend example.

There is no `line-length` setting and no preferred/maximum line width. No linter may enable code, comment, or docstring line-length checks. Long code lines and strings are valid without wrapping or `# noqa`; split only for readability or semantics. Ruff detects missing/malformed Python docstrings within its static coverage; semantic review separately covers exports, data fields, schemas, and CLI behavior as specified in DOCUMENTATION.md.

Use `>=` lower bounds for direct third-party Python dependencies in `pyproject.toml` unless a deliberate recorded decision introduces another constraint. A supported-major API boundary is such a constraint, not a prose comment: Telegram user mode declares exactly `telethon>=1,<2` in its MTProto optional dependency group. Telegram bot mode instead declares and hash-locks the aiohttp HTTP Bot API adapter and contains no Telethon. Other integrations declare any known incompatible-major ceiling explicitly and record its reason. This declaration is not the production resolution. The backend also has a reviewed `requirements.lock` containing the exact complete transitive distribution set and hashes for the selected Python/platform profile, including locked build tooling needed to build its wheel. User-mode Telegram's lock resolves exactly one reviewed/tested 1.x distribution and no 2.x candidate. Production installs use that lock with hash checking; two clean builds of one release must resolve identical distributions. Record the lock digest and realized package/file manifest in the release artifact.

`requirements-dev.lock` similarly locks the complete local production/development/test/build set with hashes, including Ruff, pytest, pytest-asyncio, and editable-build tooling. The canonical non-admin local install, synthetic config, disposable dependency lifecycle, and first-operation commands are in [README.md](README.md); development does not invoke production install/update or use host secrets. Inter-service protocol constraints use the separate contract policy in [CONTRACTS.md](CONTRACTS.md).

| Dependency | Use | Declaration |
| --- | --- | --- |
| `aiohttp` | Async HTTP server/client and Telegram HTTP Bot API transport | Backend `http`, Telegram bot mode, or selected provider client that actually imports it |
| `asyncpg` | Raw async PostgreSQL; no ORM | Backend database profile only |
| `aio-pika` | Async AMQP | Broker profile |
| `qdrant-client` | Async vector store | Vector-store profile only, never diagnostics/upstream-schema-only |
| `telethon` | Optional Telegram user-mode MTProto 1.x | `telethon>=1,<2` only for `telegram.mode=user`; exact tested 1.x in the lock; absent from bot-only metadata/locks |
| `jsonschema`, `referencing` | JSON Schema and registry when imported | Backend integrations that import them |
| `pytest`, `pytest-asyncio` | Tests | Test dependency group |
| `ruff` | Lint/format | Development dependency group |

Declare every direct import even if another package currently brings it transitively. Keep optional drivers out of core import chains; lazy imports allow tests and unrelated tiers to load shared modules without optional packages. During provisioning, create a new staged virtualenv and install the exact hash-locked dependencies/build backend. Materialize and verify contracts before any build. Build in that verified environment without creating an isolated second toolchain:

```sh
<staged-venv>/bin/python -m pip wheel --no-build-isolation --no-deps --no-index --find-links <locked-wheelhouse> --wheel-dir <new-staged-wheel-dir> .
<staged-venv>/bin/python -m pip install --no-deps --no-index <exact-built-wheel>
```

Preflight proves the realized build backend and every dynamic `get_requires_for_build_wheel` requirement are present in the reviewed lock; no build step may acquire an unreviewed distribution. After locked artifacts have been acquired, run packaging with networking disabled and verify the installed wheel/resources from a neutral directory. Reuse an intact matching release without launching an installer; changed or damaged artifacts are rebuilt in a new stage, never force-reinstalled into the active environment. See [DEPLOYMENT.md](DEPLOYMENT.md).

> **Caution — final review #5, N12 (unresolved):** SemVer accepts prerelease spellings that Python wheel metadata rejects or normalizes. Before choosing a backend prerelease, define and test the supported SemVer/Python-version intersection or an unambiguous mapping, including the value returned by `/version`; do not assume the initial `0.1.0` build proves prerelease compatibility.

## 3. Runtime modules and public API

The runtime provides:

- Literal INI loading with interpolation disabled, defaults → file → `{{ENV_PREFIX}}_<SECTION>__<KEY>` overrides, and no secret values in environment configuration.
- Role-named secret loading from the literal production activation `--secret-dir` selected by the unit (or the equivalent explicit local-development directory), with no logging of values and no fallback to canonical operator credential paths.
- Structured JSON logging to stdout/journald and safe fallback to INFO for an unknown level.
- Version, source commit, artifact identity, activation ID, config generation, and non-secret runtime credential-generation identities captured once at process start from the resolved immutable release, literal unit-selected config, and secret directory, plus a fresh random `instance_id` for that process invocation. Health/version/local status return the same captured values and real PID; local status includes the generation identities. Never read the control checkout, `current` link, or canonical operator files per request; staged/no-restart code cannot change the running process’s reported version or activation.
- In signed-browser-session mode, startup-captured key generations identify key material only. Every authentication and WebSocket revalidation freshly reads the independent root-owned retirement ledger and combines it with the activation keyring using the most restrictive retirement state. Ledger read failure fails closed; code/config rollback cannot restore a retired `kid`. Opaque mode has no keyring or ledger.
- A service base/composition API, readiness notification when implemented, signal handling, and bounded runner.
- Standard-library-only provisioning until third-party installation is complete.

Every public module, function, class, method (including static/class methods), dataclass, protocol, exception, constant, and exported interface must have complete human-readable Google-style documentation covering purpose, inputs, outputs, errors, side effects, lifecycle, units, null/empty behavior, and concurrency as applicable. Type hints do not replace semantic documentation. See [DOCUMENTATION.md](DOCUMENTATION.md).

> **Caution — final review #5, N02 (unresolved):** startup identity currently covers release/INI/secret generations, but supported non-secret systemd environment overrides can change effective destinations or limits without changing that identity. The clean-environment final-path helper then validates different behavior from the actual unit. Reject/strip deployed application overrides or resolve them into immutable identified configuration shared by helper and runtime; bind that effective identity to status, drift, and rollback.

## 4. Startup, readiness, and shutdown

Startup order is part of correctness:

1. Parse arguments strictly; `--check` loads and validates config without opening runtime services.
2. Configure redacted structured logging and load config/secrets.
3. Construct dependencies without doing hidden blocking work.
4. Open shared pools/clients with bounded timeouts.
5. Ensure application-owned broker topology before consumption, when enabled.
6. Connect downstream dependencies needed to handle a durable backlog before subscribing.
7. Start HTTP/WebSocket intake and supervised tasks; report readiness only when required work can run. Accept the companion socket unit's single `status` FD through `LISTEN_FDS`/`LISTEN_FDNAMES` without binding or changing a socket. Serve status from this already-running process, returning its real PID, startup artifact/instance, liveness, readiness, and safe capability checks for the deployer-invoked `--status` client; one-shot services have no status socket.
8. Run until the shared stop event or a fatal supervised failure. Mark local/HTTP readiness false while stopping; dependency degradation never silently becomes a healthy response.

Shutdown reverses intake before resource teardown:

1. Signal handler sets stop; it performs no heavy work.
2. Stop new HTTP work and broker deliveries; close live WebSockets so parked handlers return.
3. Publish required cancellation/final state while the publish side remains available.
4. Drain or safely cancel in-flight handlers with explicit bounds.
5. Flush critical state and only durably completed source progress; best-effort progress cannot overwrite terminal state or advance a checkpoint past pending/retryable items.
6. Close broker/channel, DB pool, external sessions, and executors with isolated timeouts.
7. Exit 0 on a requested stop. The total runtime budget is below {{SHUTDOWN_TIMEOUT_SECONDS}} plus the margin required by the systemd unit.

A stuck close must not prevent other clients from closing. WebSocket cleanup must run before the HTTP runner waits on long-lived request handlers.

> **Cautions — final review #5 (unresolved):**
> - **N01/R1-43:** this startup contract assumes an already managed process and inherited status FD, but the local first-operation recipe does not yet say who migrates a fresh database, consumes discovered endpoints, starts/awaits this process, or tears it down. Do not treat in-process pytest fixtures as proof of a clean public operation. A daemon-facing first slice needs a bounded local process owner; a headless CLI uses only its actual dependencies.
> - **A19:** `Type=simple` can be active before readiness. The activation client needs one invocation-bound monotonic startup deadline, bounded transitional retries, and permanent-failure classification; the first refusal/timeout is not a permanent failure. Test a healthy dependency just inside the deadline, one beyond it, and an intervening restart.

## 5. Async and failure-handling rules

- Never block the event loop. Use async drivers; offload CPU-heavy parsing, workbook/archive generation, blocking libraries, and subprocess-heavy work. Bound subprocess execution and output.
- Track tasks and retrieve exceptions. A background loop catches its documented transient dependency failure and continues; cancellation is never swallowed as an ordinary application error.
- Every offload has a bounded submission semaphore and queue, plus a caller budget covering queue wait, execution, and cleanup. Running, queued, and timed-out-but-unfinished operations all consume capacity; none becomes an invisible detached worker.
- Awaiting `asyncio.to_thread()` or an executor future with a timeout cancels only the wait. A running `Future.cancel()` does not stop a thread already executing, and executor `shutdown(wait=True)` can exceed the service stop budget. Prefer native library/driver deadlines and cooperative cancellation checked during blocking loops and before/after side effects. Keep unfinished work tracked and visibly `cancelling`/`retained`; never report it as stopped merely because its caller received a timeout.
- Work without a reliable native deadline or cooperative stop runs in a supervised, resource-bounded worker process when hard termination is required. Stop intake and cancel queued work first; terminate the isolated process/group on deadline, bound reaping/output cleanup, and never wait indefinitely for an executor containing a stuck thread. Process termination must not leave an ambiguous durable state masquerading as success.
- A retry or replacement waits until the old operation is confirmed stopped or is fenced by an attempt token checked at every state transition. Use the same stable idempotency key for logical external effects and reconcile an uncertain outcome before repeating a non-idempotent effect. A caller timeout alone never authorizes overlapping side effects. Shutdown stops submissions, drains within the total stop budget, and includes every retained operation in readiness/capacity reporting.
- Supervised tasks restart with capped exponential backoff and jitter. Reset backoff after sustained healthy operation.
- Use one transient-failure classifier per dependency. Include relevant socket/timeouts and driver transient classes; do not classify bad credentials, constraints, malformed payloads, or authorization as retryable outages.
- Bound connection establishment, pool acquisition, and individual commands. Do not retry a long connect timeout enough times to defeat its budget.
- A whole dependency outage abandons the pass as a dependency outage. Do not convert it into per-item misses, deletions, retractions, or retirement.
- Isolate item failures without starving siblings. If a batch write fails, use a reviewed fallback that identifies and durably records every item's applied/retryable/quarantined disposition; never log-and-drop an item or silently discard the batch to advance progress.
- Hold pooled DB connections only for DB work, never across external network calls.
- Diff snapshots before rewriting where it saves meaningful load; batch writes and apply related remote mutations once.
- Use deterministic ordering with a unique tiebreaker. Bound pages, batches, payloads, and numeric inputs.

## 6. Persistence

The reference database layer uses asyncpg and handwritten parameterized SQL. Dynamic identifiers are never taken directly from requests; map a validated public name to a server-side descriptor and constrain any identifier used in generated SQL.

Use:

- Ordered, immutable, checksummed SQL migrations with database-scoped serialization and a transactional ledger. Apply compatible expand/contract migrations under the coexistence and rollback rules in [DATABASE-SETUP.md](DATABASE-SETUP.md) and [DEPLOYMENT.md](DEPLOYMENT.md), not merely before new code starts.
- Normalized columns for queried fields plus raw JSON/JSONB when source fidelity or later projection matters.
- Stable identity and an explicitly versioned canonicalization/hash algorithm for content identity. Never change a frozen hash algorithm in place.
- Latest-state and history tables only where their semantics differ; document which one each read uses.
- Separate source checkpoints, per-record dispositions, and `last_completed_poll_at`. A source-specific deterministic order has a unique tiebreaker; checkpoint movement requires a durable `applied` or `quarantined` disposition for every item below it. Retryable/pending items block a contiguous high-water mark.
- Bounded replay overlap with deduplication by stable source identity. Empty polls update only source liveness, not the source checkpoint or current wall-clock high-water mark. A failed/truncated poll updates neither liveness nor checkpoint. A quiet source retains its checkpoint without cold-backfilling.
- Atomic data/disposition/checkpoint commits wherever the same store supports them. Across stores, persist the idempotency key and durable disposition before the external effect, recover by re-reading/replaying, and never pretend two independent writes were atomic.
- Atomic or explicitly partial batches with one durable outcome per item. A failed item is retried with backoff or quarantined with its payload identity/error; it is never logged and silently dropped to let the cursor advance. Never infer absence from incomplete pagination or a shutdown-truncated read.
- Named IANA timezone boundaries for calendar behavior; store instants in UTC and define month/day overlap precisely.

Install/update never silently performs a historical backfill. Operator backfills are purpose-built, idempotent, bounded/streamed, observable, and safe to rerun. See [DATABASE-SETUP.md](DATABASE-SETUP.md).

> **Caution — final review #5, N04 (unresolved):** deterministic source ordering and bounded replay overlap do not guarantee recovery of a sequence value that becomes visible only after the cursor/snapshot advances. Do not claim this persistence pattern is sufficient for SQL pollers/outboxes without an enforced visibility bound, per-row recoverability, commit ordering, or durable reconciliation.

## 7. Optional worker platform

A worker platform is appropriate for several long-running routines sharing runtime resources. The instantiated descriptor uses `{{JOB_NAME}}` as its code identifier and `{{JOB_LABEL}}` as its human-readable label; the retry default for explicitly transient operations is {{RETRY_LIMIT}} attempts unless the operation defines a smaller budget.

- `Job` defines the lifecycle; a polling specialization implements a pass and next delay; event-driven workers register handlers and await stop.
- A manager opens declared shared resources and supervises each worker independently. A crash does not kill unrelated workers.
- The enabled-worker registry is code unless dynamic registration is an explicit requirement. Cadence and policy boundaries live with the worker; only defensible host tunables appear in config.
- Each worker owns name-prefixed or schema-scoped storage and cursors. Workers do not share mutable domain tables accidentally.
- A frozen, import-light descriptor may contain public name, label, UI sections, storage mapping, and liveness field. Keep storage details server-side.
- Registry/descriptor consistency is asserted at startup or in a smoke test. Missing descriptors fail visibly rather than hiding a worker from operational UI.
- Liveness matches reality: polling workers may expose `last_completed_poll_at` for a completed source response, including an empty one, but keep it separate from source checkpoint and pending/failed dispositions. Failed polls do not advance it. Event workers need an honest event/connection signal and must not query a nonexistent poll column.

Workers remain supervised within the backend process; shared scarce external sessions are owned by one manager.

## 8. HTTP and WebSocket backend

<!-- guard:backend-http-listener -->
When `http=true`, backend aiohttp binds {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. The listener serves `/health`, `/version`, the stable error envelope, the authentication/authorization boundary, bounded parsing, and consistent dependency failures from [CONTRACTS.md](CONTRACTS.md).
<!-- endguard:backend-http-listener -->

<!-- guard:backend-public-proxy -->
For the reference public site, nginx proxies to {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. The backend owns both direct and public-route health identity.
<!-- endguard:backend-public-proxy -->
API-only loopback mode does not acquire nginx/domain/TLS settings unless a separately reviewed ingress explicitly adds them.

UI hints are never authorization. Resolve a requested resource/tenant/job against backend permissions on every endpoint and at WebSocket handshake. Re-check grants during long-lived connections when revocation must take effect promptly.

<!-- guard:backend-websocket-rules -->
When `websockets=true`, the route is {{WS_PATH}} on backend HTTP:

- Apply the exact Origin/absent-Origin, trusted-client, frame/message/send-queue, and slow-client close bounds in [CONTRACTS.md](CONTRACTS.md).
- Send an initial snapshot/heartbeat and then the documented cadence {{HEARTBEAT_INTERVAL_SECONDS}}. Establish the snapshot revision and delta buffer atomically, chain deltas by base revision, and replay or fully resynchronize on reconnect; never merge an unbounded “current” snapshot with concurrent events.
- Group subscriptions by validated scope and query once per active scope where practical.
- Distinguish service liveness, dependency health, and source freshness.
- Re-check authentication/authorization and close revoked or stale sockets.
- Close every socket during shutdown before awaiting handler cleanup.
- Do not install browser code or retain `FRONTEND.md` unless `browser_ui=true`.
> **Caution — final review #5, N13 (unresolved):** aiohttp's public `WebSocketResponse` exposes `max_msg_size` for reassembled messages, not independent wire-frame and fragment-count enforcement, and compression must be set explicitly. Do not claim the three inbound limits are enforced merely by setting that constructor argument. Name and test the actual layer for each bound or revise the published contract.
<!-- endguard:backend-websocket-rules -->

Large synchronous exports run off the event loop. Binary success responses retain JSON errors.

<!-- guard:backend-protected-downloads -->
Large file delivery may use `X-Accel-Redirect` only when `protected_downloads` selects managed nginx. The backend authorizes the route/resource, owns the artifact-writing runtime, maps opaque IDs to canonical paths beneath the dedicated nginx-readable download root, and never trusts an unvalidated redirect header. The download root and every backend-created nested directory use setgid mode `2750` with the root-policy-selected nginx group (or an explicitly equivalent tested default-ACL policy); ordinary `0750` alone does not inherit that group. The backend creates each temporary file in its final destination directory inside that tree, sets `0640`, and atomically renames it there so creation and replacement preserve nginx readability without granting write access.
<!-- endguard:backend-protected-downloads -->

## 9. Distributed apply and batch semantics

Implement the ordered desired/observed-state protocol in [ARCHITECTURE.md](ARCHITECTURE.md), including its persistent controller epoch, generation, and frozen content hash. In particular:

For shared full replacements, implement the editor’s `expected_revision` at the controller’s write boundary before assigning a generation. Serialize scoped-key lookup and acceptance with a conditional update or lock plus a uniqueness constraint in one transaction. Reauthorize an identical retry and return its prior disposition, including `result_expired` if appropriate. A changed base under that saved key conflicts. A new key with a stale base fails without changing the resource, advancing its generation or publishing an intent. Follow the transport-specific conflict contract in [CONTRACTS.md](CONTRACTS.md).

- A higher generation supersedes; an older generation is stale and performs no mutation. Equal generation/equal hash and higher generation/same hash are no-ops only after freshly re-read actual content equals desired content; equal generation/different hash is rejected or quarantined without mutation.
- Persist accepted generation, desired hash, last verified actual hash, and per-resource repair authority per resource across restart. Return actual re-read state with that accepted generation/hash, never stale input or a cached result mislabeled as observed state.
- Serialize per-resource apply or use a fenced durable claim so an old attempt cannot commit after a newer one. External side effects use stable idempotency keys and uncertain-outcome recovery; do not hold a DB pool connection across the call.
- Resync and heartbeat preserve the latest accepted generation/hash and actual verification state. On external content drift, controller-authoritative resources use a fresh fenced repair attempt/operation ID with idempotent complete-content apply; operator-authoritative resources remain `drift_repair_required` until an authorized transition. Periodic reconciliation follows the same rule, so drift cannot survive as a perpetual duplicate no-op. Controller reset requires a continued sequence or explicit authenticated epoch/re-enrollment transition, never silently restarting at 1.
- Validate before mutation and preserve unknown/local-only fields using a merge policy rather than rebuilding and dropping them.
- Group a multi-item operation into one read/modify/apply cycle and one expensive apply where possible.
- Define malformed batch, item failure, allocation failure, and apply failure separately. All-or-nothing operations validate all allocations before writing. Idempotent removal/toggle treats an already desired state as success.
- Return one durable result per requested item for partial-success operations and an explicit whole-operation error for global failures. Never infer item success from optional payload presence; use the explicit `ok` field.

## 10. Operator tools

Place hand-run tools under `scripts/` with their own README in an instantiated project. They reuse runtime config/secrets and domain projections rather than creating parallel plumbing.

Every tool documents:

- Purpose, required service state, credentials, and whether it reads or mutates.
- Config overrides without exposing secrets in arguments.
- Idempotency, resume, dry-run, batching/streaming, timeouts, and exit codes.
- Whether it survives SSH disconnect. Long foreground tools require `tmux`, `systemd-run`, or a durable server-side request.
- Durable request ID, progress heartbeat, final report, and reattach/status command for long server-side operations.
- Recovery after restart: startup drain plus periodic reconciliation where notifications are only a latency optimization.

A tool sharing an exclusive external session must not run concurrently with the service unless the external protocol explicitly permits it.

### Durable request claims and attempt fencing

Every long server-side operation follows one store-backed claim protocol; Telegram operator requests instantiate the same rules rather than maintaining a status-only variant:

1. Scope every caller-known idempotency key by authenticated caller/tenant and a contract-defined key namespace; the literal key is not globally unique and lookup by key alone is forbidden. Before acceptance, authorize and commit the scoped key, internal `request_id`, operation, target, canonical payload identity, and initial `pending` state. Store status, owner instance, `attempt_id`, monotonic `fencing_token`, lease expiry, progress, result, and safe error/uncertainty metadata durably.
2. On every retry/status lookup, reauthenticate and reauthorize the caller before revealing any outcome. An authorized identical retry in the same scope returns the recorded pending/final outcome. Reuse with changed operation, target, or payload bytes/canonical identity returns `409 idempotency_conflict` without new effects. Two callers may use the same literal key without seeing or suppressing each other's requests; an unauthorized/revoked caller receives the normal disclosure-policy rejection, never the stored result.
3. Claim in one atomic transaction using a row lock or conditional update. Only `pending`, `retry_scheduled`, or a `running` request whose lease has expired is eligible. The same transition sets a fresh random attempt, increments the never-reused fence, records the owner and a new bounded lease, and returns exactly one claimed row. A competing claim observes the new lease/fence and affects zero rows; terminal states never return to running.
4. Every lease extension, heartbeat/progress write, retry scheduling, and terminal result is a compare-and-swap conditioned on internal request ID, exact attempt/fence, and expected `running` state. Exactly one changed row is required. A delayed old attempt therefore cannot overwrite progress or a result even after the replacement is also `running`; terminal results are immutable. Never reset all running requests to pending on startup without assigning a new fenced claim.
5. Recover expired leases on startup and at a bounded periodic interval, with notification as an optimization only. Claim recovery through step 3 rather than reusing the old attempt. Retain attempt history and use the store's authoritative clock or an explicit clock-safe lease design.
6. Use internal request ID plus logical step ID as the idempotency key across attempts. Check attempt/fence before each state transition and immediately before external effects; pass and verify it at targets that support fencing. Where a target cannot fence, serialize through the single external-session owner and reconcile actual state after a lost response before repeating an irreversible effect. A stale worker may not overwrite new state or turn an uncertain effect into a duplicate.
7. The progress helper performs no external operation, is cancelled/awaited before final compare-and-swap, and cannot advance terminal state. Late progress/final responses lose their CAS and stop that attempt. Offloaded work also follows the cancellation/capacity rules above so an await timeout does not create an unfenced second effect.

The request store retains a unique logical identity across result-body compaction and all legal replay sources, including a scheduled occurrence. Implement the tombstone, expired-retry and restore rules in [CONTRACTS.md](CONTRACTS.md). Verify retention in the same transaction as compaction. An unresolved external effect remains pending/unknown until reconciled against its logical key. A scheduled launcher commits the occurrence and recoverable intent before starting a fresh fenced attempt.

> **Cautions — final review #5 (unresolved):**
> - **N09:** the owner-write predicate above checks request/attempt/fence/running but not lease expiry. Before a replacement arrives, an expired owner can therefore renew or finalize. Decide whether expiry ends ownership or only licenses takeover; a hard lease requires an authoritative unexpired-lease predicate and target fencing/uncertain-effect handling. Test late renewal/completion after expiry without running the reconciler, then after takeover.
> - **A12/R1-23:** terminal immutability also means RabbitMQ's authorized same-ID quarantine redrive currently has no legal claim transition. Do not reopen terminal history or call redrive complete until a recoverable quarantine state or linked audited attempt is defined and two concurrent approvals produce one logical effect.

## 11. Backend completion checklist

- Python 3.13+ is selected dynamically and used through every executable path.
- The sole Ruff configuration selects `D`; a deliberately undocumented public Python function fails lint. Separate semantic review covers exports, field units/defaults, schemas, and CLI behavior; no line-length check is enabled.
- Config parsing and `--check` fail legibly; optional bad values use documented defaults while malformed files fail closed.
- Tasks, retries, timeouts, shutdown, and resource ownership are tested, including stalled offloaded work, bounded process exit, retained capacity, fenced retries, and no duplicate effect. Durable request attempts reject late progress/terminal writes after a replacement claim.
- A clean non-admin local checkout installs its exact development lock, uses synthetic config/disposable dependencies, and proves the first operation and failure; backend and contract `VERSION` sources and dependency metadata match the built artifacts.
- Optional features have import-purity and install/run isolation tests; headless/API-only/static-UI/bundled-UI fixtures instantiate the exact backend listener, unit, dependencies, and credentials.
- Selected API, persistence, contract, and operator flows have success and failure coverage.
- The first product operation is exercised end to end in the requested target environment as required by [TESTING.md](TESTING.md); headless jobs/CLIs do not acquire a web server just for evidence.
