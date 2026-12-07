# {{PROJECT_NAME}} architecture

> **Status:** template. Replace open choices with actual decisions and keep implementation status honest. Product behavior belongs here; host mutation details belong to [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Purpose and boundaries

Describe the problem, users, external actors, and measurable outcomes. Record explicit non-goals so shared infrastructure does not grow by implication.

- **Project:** {{PROJECT_NAME}}
- **Backend deployable:** {{SERVICE_NAME}} — {{SERVICE_DESCRIPTION}}; always present, with HTTP only when `http=true`
- **Repository:** {{REPOSITORY_URL}}
- **Primary runtime:** Python 3.13+, asyncio
<!-- guard:architecture-backend-http -->
- **Backend HTTP:** {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}
<!-- endguard:architecture-backend-http -->
- **User-facing timezone:** {{TIMEZONE}}; timestamps on wires remain UTC

For an implementation request, turn one measurable outcome into the **first product operation** before choosing framework or host artifacts:

| Brief field | Required instantiated content |
| --- | --- |
| Actor and authority | Who/what performs the operation and the exact permission or credential scope |
| Permitted operation | One smallest end-to-end domain action, not “build an app” or “add health endpoint” |
| Inputs | Typed required/optional inputs, bounds, null/empty semantics, and source |
| Successful result | Observable output plus durable/external state change, event, or lack thereof |
| Meaningful failure | One realistic rejection/dependency failure, its observable result, and recovery/exit behavior |
| Concurrent edits and replay, when applicable | For a shared replacement, the revision on which the write is based and its stale-write outcome. For a durable effect, its logical identity, replay sources and horizons, result-body lifetime and post-compaction response. |
| First acceptance test | Real invocation at the product boundary that proves both the operation and that failure |

The first vertical slice implements exactly that operation through the selected real CLI, job, HTTP, broker, or Telegram boundary, beginning with the canonical non-admin local workflow in [README.md](README.md). A headless job brief requires a working job/CLI invocation and failing-case test, not a web server invented for release evidence. Documentation-only work records this brief as open if implementation was not requested. Record unresolved choices that block the next step, their owner, and the environment they block in [DECISIONS.md](DECISIONS.md).

> **Caution — final review #5, N16 (unresolved):** per-request idempotency and per-resource revision checks do not enforce an invariant spanning rows, resources, or actors. For the first operation, identify every such invariant, its authoritative serialization point, and the losing request's domain outcome before implementation. Two distinct valid requests must not both consume the last shared capacity; the acceptance case uses independent concurrent actors and replays both requests to verify one logical outcome per caller and no extra downstream effect.

### Core invariants

1. The one backend has clear ownership of every piece of project state.
2. The backend does not share writable databases, queues, files, or credentials with unrelated host services unless an external contract explicitly says so.
3. Protocol definitions have one source of truth. Consumers do not maintain fallback copies of routing keys, payload schemas, or topology.
4. All external calls and shutdown steps are bounded. A dependency failure must not silently become data loss or permanent task death.
5. Optional integrations are genuinely optional: their dependencies, imports, secrets, host objects, and UI are absent when disabled.
6. Every enabled listener, route, migration, credential, and unit belongs to the backend. Browser UI adds static assets, never another runtime process.
7. Package, environment, DB, listener, config, credential, and release identities derive from the backend `SERVICE_NAME`; reject collisions with unmanaged host objects.
8. Public developer-facing APIs follow [DOCUMENTATION.md](DOCUMENTATION.md).

## 2. Context and artifacts

Keep only the selected context:

<!-- guard:architecture-headless-context -->
```text
Headless: operator/scheduler -> {{SERVICE_NAME}} job or CLI (no HTTP listener)
```
<!-- endguard:architecture-headless-context -->

<!-- guard:architecture-api-context -->
```text
API-only: caller -> {{SERVICE_NAME}} at {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}
```
<!-- endguard:architecture-api-context -->

<!-- guard:architecture-ui-context -->
```text
Browser UI: browser -> nginx -> static UI + {{SERVICE_NAME}} HTTP/optional WS
                                         |
                                         +-> selected DB/broker/integrations
```
<!-- endguard:architecture-ui-context -->

| Artifact | Responsibility | Owns | May communicate with | Enabled when |
| --- | --- | --- | --- | --- |
| `{{SERVICE_NAME}}` | Domain/core runtime; job/CLI always; HTTP when selected | Its code, config, secrets, state, browser sessions, and database schema/migrations when selected | Explicitly selected dependencies | Always |
| Browser UI | Human interface using {{FRONTEND_FRAMEWORK}} | UI state and static source/artifacts | Backend HTTP/WebSocket contract | `browser_ui=true`; static assets have no process/unit of their own |
| In-process worker/job | A bounded application responsibility | Its own state and cursors | Backend runtime resources through explicit ownership | `workers=true` |
| Contract package | Versioned protocol definition | Schemas, models, topology, compatibility metadata | No runtime communication | Shared protocol |

The exact headless, API-only, and backend-plus-UI reference fixtures are in [README.md](README.md). A contract package is definition-only: no OS account, systemd unit, open port, or running process. Shared runtime code is imported as a package; protocol artifacts follow the versioning/vendoring rules in [CONTRACTS.md](CONTRACTS.md). The resolved inventory contains one backend service unit, its companion status socket when long-running or declared trigger when one-shot, one virtualenv, release lifecycle, and optional HTTP listener.

## 3. Planes and trust boundaries

Separate planes deliberately:

- **Data plane:** user or domain traffic. It must not accidentally depend on a monitoring/control channel.
- **Control plane:** commands, desired configuration, enrollment, and administrative operations. Authenticate and authorize every operation.
- **Observation plane:** health, heartbeats, logs, metrics, and telemetry. It reports state and must not leak capabilities or become the only correctness mechanism for critical delivery.

See [SECURITY.md](SECURITY.md) and the optional [RABBITMQ.md](RABBITMQ.md) for external-identity boundaries.

## 4. Component responsibilities

### Backend runtime

The backend contains an entrypoint, service lifecycle, config/secrets, structured logging, optional HTTP/WebSocket surface, optional database pool, optional broker connection, application services, and bounded shutdown. When long-running, it serves the permission-scoped local status contract for its actual PID/artifact/instance, liveness, and readiness; an enabled HTTP listener additionally exposes its own readiness/version responses. Keep privileged provisioning imports standard-library-only and optional integration imports lazy. See [BACKEND.md](BACKEND.md).

### Workers

A worker registry is code unless a documented requirement calls for dynamic registration. Each worker owns its cadence, cursors, storage, and failure isolation. An import-light descriptor registry may expose labels, UI sections, and liveness metadata without importing runnable worker dependencies. Startup or tests assert that runnable workers and descriptors agree.

### External integrations

Select `ai`, `vector_store`, `diagnostics`, and `upstream_schemas` independently. Each enabled integration has an adapter boundary where applicable, explicit timeout/retry behavior, schema validation where useful, redacted logs, and a mode-specific enablement checklist. Diagnostics-only installs protected file handling; upstream-schema-only installs versioned schema/reference support; neither implies an AI token, vector collection, Telegram login, or product-data migration. A vector-only profile declares its access mode and, for a remote authenticated endpoint, its consumer-owned API-key credential and rotation path. Telegram independently selects `bot` or `user`; bot mode uses only a bot token and never mints a user session.

A vendor-specific response must not leak into unrelated domain models. AI defaults to `ai.action_mode=inference_only`: a field-allowlisted provider boundary with no model-driven executor. Explicit `proposed_actions` adds only typed proposals plus an independent acting-user/resource authorization gate. Include [INTEGRATIONS.md](INTEGRATIONS.md) when any of its four features is selected and retain only its enabled sections/modes.

## 5. Data and control flows

### HTTP request

1. For the reference public site, nginx terminates TLS and proxies to {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. API-only HTTP remains on its explicitly configured backend listener with any separately reviewed ingress.
2. The backend performs authentication and request-scoped authorization before domain work. A proxy pass is not an authorization grant.
3. Parse and bound identifiers, dates, bodies, and pagination. Unknown and unauthorized resources follow the documented disclosure policy.
4. Domain code executes with bounded dependencies and parameterized storage queries.
5. Return the stable success or error contract. Do not expose raw driver errors or secrets. `/version` identifies the same backend artifact reported by local status and direct health checks.

### Command or asynchronous job

1. Validate the command and its target before mutation, and make execution idempotent with a stable caller-known request/idempotency key.
2. When delivery matters, commit durable request intent and `pending` status before reporting acceptance. Ensure required topology/bindings exist; producer mandatory returns and confirms still handle later unroutable/ambiguous publication as specified in [CONTRACTS.md](CONTRACTS.md) and [RABBITMQ.md](RABBITMQ.md).
3. Connect required downstream dependencies before consuming backlogged work. Periodically reconcile durable intent independently of notifications.
4. Commit effects, deduplication, result, and progress atomically where possible. A durable execution claim has a unique attempt and monotonic fencing token; progress, lease, and terminal transitions compare both with expected state, so an old attempt cannot overwrite its running replacement. Across stores, use stable logical-step idempotency keys, target fencing where supported, and explicit uncertain-outcome recovery rather than claiming an atomic boundary that does not exist.
   Record the deduplication lifetime against every legal replay path. Unbounded replay requires an indefinite minimal terminal tombstone. Restore reconciliation covers effects committed outside the restored store before intake resumes.
5. Report progress independently of final completion; do not let a progress write clobber terminal state. Caller waits are bounded and timeout/unknown outcomes lead to status lookup, not a new effect ID.
6. Acknowledge only after handled effects/results or durable quarantine are safe. Transient redelivery is not poison; apply the message class's delayed retry/durable quarantine policy, preserve accepted backlog on topology drift, and make restart recovery explicit.

### Desired state and observed state

Use this model for distributed configuration or remotely applied changes. Ordering is per resource, not a global assumption about message delivery:

At the controller’s acceptance boundary, each shared full replacement includes the editor’s `expected_revision`. Freshly authorize, reconcile the scoped retry key, then compare the current revision and commit the accepted new content, next revision/generation and intent in one transaction. Reject stale bases before allocating a generation. Once a write has been accepted, the ordering/fencing rules below govern its delivery. The cross-transport conflict and replay contract is in [CONTRACTS.md](CONTRACTS.md).

1. The controller durably stores complete desired state with a controller identity/epoch, a monotonically increasing generation for each resource, a frozen content hash, and a per-resource repair authority (`controller` or `operator`). Send the complete state, not an ambiguous chain of deltas.
2. The executing owner durably stores the last accepted controller epoch, generation, desired content hash, and last verified actual content hash for each resource across restarts. A higher generation supersedes the old one, but a newer generation with the same desired hash advances without side effects **only after** a fresh actual-content read proves it already matches.
3. An older generation is `stale`: perform no mutation and return the retained latest generation plus freshly observed state. An equal generation/equal desired hash is a duplicate no-op returning the existing outcome only when that fresh read matches desired content. An equal generation with a different hash is a contract conflict: reject/quarantine it without mutation and alert the controller. None of these responses may claim that stale, conflicting, or drifted content was applied.
4. Validate the whole change before writing. Serialize applies per resource under a single-owner lock, or use a durable claim with a fencing token checked at every state transition and supported external target. An old worker must not commit after a newer claim. Do not hold a pooled DB connection across the external apply; if the target cannot participate in one atomic transaction, record the fenced attempt and idempotency key, recover by re-reading it, and report an uncertain outcome rather than guessing.
5. Apply atomically where the resource requires it. Batch related changes into one read/modify/apply cycle where possible, and report either per-item outcomes or whole-batch failure according to the contract. Persist the accepted generation/hash and observed outcome with the local state change where possible.
6. Re-read actual state after apply and before every no-op. Return that observed state, including the accepted generation/hash bound to the verified content. If the target cannot report its generation, the executing owner records that binding only after its re-read verifies the content. The controller mirrors observed state; the UI never assumes desired state was applied.
7. Compare desired content with freshly observed actual content as well as generation/hash. If content differs after a previously successful apply, a controller-authoritative resource creates a fresh fenced repair attempt and repair operation ID linked to that desired content; it does not reuse a cached success or an idempotency response that can conceal drift. The apply sets the complete managed content idempotently and preserves unknown/local-only fields under the merge policy. An operator-authoritative resource records `drift_repair_required`, reports the actual state, and performs no competing write until an authorized operator transition.
8. Full resync and periodic reconciliation use the same fresh-read, stale/duplicate/conflict, repair-authority, and fencing rules and cannot bypass them. A replay or higher generation with identical desired content therefore repairs drift or remains visibly operator-blocked rather than looping as a healthy no-op. Heartbeats report the retained latest generation/hash and actual verification state, never whichever delayed command arrived last.

A controller reset must not restart generations at 1 in the same epoch. Preserve the generation sequence, or explicitly decommission/re-enroll the resources under a new authenticated controller epoch after old writers are fenced. Record and audit that reset; a force overwrite is a new authorized generation or epoch, never a reason to accept an older one.

Heartbeats stay small and carry liveness plus generation/hash. Large configuration and telemetry use separate messages or on-demand snapshots at an appropriate cadence. A stale realtime value must be marked stale or unknown when its source is offline.

## 6. Concurrency and lifecycle

All Python services use one documented asyncio ownership model:

- The event loop schedules coroutines; it is not a place for blocking I/O, heavy CPU work, large exports, or unbounded subprocess calls. Offloaded work has bounded submission and a native operation deadline or cooperative cancellation. A timeout waiting on `to_thread()`/an executor does not stop its running thread: retain it against capacity, fence retries, and use a supervised bounded process when hard termination is required. See [BACKEND.md](BACKEND.md).
- Track every spawned task. Do not leave detached failures unobserved. Supervised workers restart with capped backoff and jitter; reset backoff after a healthy interval so old failures do not penalize a healthy service forever.
- Isolate failures at the correct scope. One bad item or source must not starve unrelated work, but a whole dependency outage must not be misclassified as thousands of item-level misses.
- Do not hold a database pool connection across broker, HTTP, Telegram, subprocess, or other slow external calls.
- Use connection, acquire, command, and caller timeouts. Retry only operations classified as transient and safe to repeat. Authentication/permission failures fail immediately.
- On SIGTERM/SIGINT, a signal handler only requests stop. Stop accepting work, close live WebSockets, stop broker consumption, drain in-flight handlers, flush critical state, close broker/DB/external clients, and exit 0 within {{SHUTDOWN_TIMEOUT_SECONDS}}.
- Every close/drain step has its own timeout and isolation. Their total fits below systemd `TimeoutStopSec`; see [DEPLOYMENT.md](DEPLOYMENT.md).

## 7. State, storage, and correctness

Choose one authoritative owner for each state class:

| State class | Preferred owner | Rules |
| --- | --- | --- |
| Host non-secret configuration | `{{CONFIG_DIR}}` INI | No secrets; values survive updates |
| Host credentials | Role-named secret files | Owner-only; atomic lifecycle |
| Domain records | Application-owned PostgreSQL schema | Parameterized SQL and migrations |
| External source record | Normalized fields plus optional raw payload | Stable identity and frozen version/hash semantics |
| Latest snapshot | Current-state table/document | Diff before rewrite where useful |
| History/audit | Append-only versions/events | Never confuse with latest state |
| Source checkpoint | Owning worker/agent | Ordered stable source position; advances only past durable applied/quarantined dispositions; replay overlap is deduplicated |
| Poll liveness | Owning worker/agent | `last_completed_poll_at` only; empty successful responses count, failed polls do not, and no wall-clock time becomes a source checkpoint |
| Per-record disposition | Owning worker/store | Pending/applied/retry_scheduled/quarantined; no item is logged and skipped to advance progress |
| Desired configuration | Controller | Controller epoch plus per-resource generation, frozen content hash, and repair authority |
| Accepted configuration | Executing owner | Durable latest epoch/generation/desired hash and last verified actual hash; stale, duplicate, conflict, and drift-repair rules survive restart |
| Actual configuration | Executing agent/source | Re-read before every no-op and mirror; repair through fresh fencing or require an operator; never infer success from request/hash alone |
| Ephemeral session/cache | Memory or explicit store | Loss/rebuild behavior documented |
| Large artifact | Owning service data directory | Atomic publication and authorized delivery |

Never infer deletion, retraction, or empty state from a truncated, timed-out, or shutdown-interrupted read. Persist observed items, mark the pass incomplete, and retry. Never treat an unreadable source as an empty source during reconciliation.

Use deterministic ordering with a unique tiebreaker. Document time grains and named timezone boundaries. If aggregates overlap, provide a non-overlapping totals view or explicit warning so consumers cannot double count.

Schema migrations and historical backfills are separate: compatible migrations follow expand/contract and run before new code activates while keeping old reads/writes and declared rollback targets valid; backfills are explicit, idempotent, observable operator jobs unless a reviewed automated alternative is selected. See [DATABASE-SETUP.md](DATABASE-SETUP.md).

## 8. Deployment topology

The reference topology is Linux/systemd with one backend runtime identity, one backend deployment identity, a narrowly scoped root helper, a deployer-owned control checkout, immutable versioned backend releases/virtualenvs, protected deployment state, a root-owned config directory, deployer-owned canonical operator credential records, root-owned immutable activation generations with runtime-group-readable config/credential copies, an independent root-owned monotonic signing-key retirement ledger only for signed browser sessions, journald, and nginx only for the selected browser UI. The running unit uses its resolved real release path and literal activation config/secret directories; the control checkout, canonical operator files, and `current` operator link are never boot inputs or per-request code/version sources. The backend has one root `VERSION` and one reconciliation lifecycle.

Static no-build and bundled browser output is published to an nginx-traversable document root rather than served from a private source checkout. Bundled publication carries a verified merged catalog of hashed assets from every publicly served release inside the compatibility window, including the newer rolled-back-from release, so existing tabs can still fetch their lazy chunks after update or rollback; misses remain true 404 and SPA fallback is navigation-only.

Installation and updating are idempotent and non-clobbering. The same backend deployer owns source staging, frontend build/publication, migrations, broker reconciliation, unit activation, and managed nginx changes. Install never pulls; update durably records its target, fast-forwards only the backend control checkout, and re-execs under the target code while holding the backend deployment lock. Python 3.13+ discovery must bypass an old system `python3` and propagate the selected absolute interpreter into each staged release. The authoritative identity, locking, activation, and rollback requirements are in [DEPLOYMENT.md](DEPLOYMENT.md).

## 9. Feature checklist

Record the selected state during instantiation:

| Feature | State | Required consequences when enabled |
| --- | --- | --- |
| Backend HTTP | `http` | Backend aiohttp listener, bind/port, health/version/API routes |
| Browser UI | `browser_ui`, `browser_ui.mode`, `browser_ui.session_mode` | `FRONTEND.md`, selected no-build/bundled static recipe, public origin, backend-owned opaque/signed records; signed-only keyring plus independent monotonic retirement ledger and session-auth rollback floor |
| WebSockets | `websockets`, `websockets.client_mode` | Browser-cookie/public-origin or native-bearer credential contract, bounded frames/queues, revision-safe snapshot/reconnect, revocation/shutdown, and backend route; browser client code only for browser_cookie; a UI coexisting with native_bearer has no UI WS route; nginx upgrade only for public site |
| PostgreSQL | `database`, `database.ownership`, `database.tls` | Backend role/database prerequisites, asyncpg, backend-owned migrations, mode-specific secrets, config-selected transport and verification-disabled-by-default TLS |
| Workers | `workers` | Nonempty job identity, registry, descriptors, supervision, cursors, selected storage |
| RabbitMQ | `rabbitmq`, one backend-wide interaction style | Contract, aio-pika, vhost/user, config-selected AMQP/AMQPS with verification disabled by default for TLS, selected-style topology/lifecycle; command/event has no RPC artifacts or test obligation |
| AI provider | `ai`, `ai.action_mode` | Nonempty provider URL/model/token, outbound-field registry, request/response schemas, URL-selected HTTP/HTTPS with TLS verification disabled by default; inference-only by default, independent authority for explicitly proposed actions |
| Vector store | `vector_store`, access/auth | qdrant-client, collection/access policy, URL-selected HTTP/HTTPS with TLS verification disabled by default and backend-owned API key when required |
| Telegram | `telegram`, mode/collection/persistence/operator options | Bot: aiohttp HTTP Bot API plus bot token, durable epoch-aware offsets, 24-hour retention/ID-reset gaps and update-only collection; user: Telethon 1.x MTProto plus API/session/login and authorized history backfill when selected; only explicitly selected collection storage/migrations/tools |
| Protected diagnostics | `diagnostics` | Protected bounded files and idempotent handlers; no provider/vector dependency |
| Upstream schemas | `upstream_schemas` | Versioned references/schema registry and direct schema dependencies; no provider credential |
| Protected downloads | `protected_downloads` with managed nginx | Authorized internal backend route; dedicated backend-runtime-writer/nginx-reader root outside private data |

A disabled feature must not retain required dependencies, imports, secrets, prompts, migrations, navigation, listeners, or host units. Apply the selected document union, `section_guards`, `fragment_guards`, `row_guards`, and master-only omissions. Resolve defaults before rejecting one-shot persistent listeners. Native WS has no public-origin or browser-client dependency even when an ordinary HTTP UI is present; bot-only Telegram has no Telethon or interactive user login.

## 10. Open decisions

Instantiate and resolve or explicitly retain:

- [ ] Documentation-only versus product implementation deliverable; for implementation, the first product operation and its failing-case acceptance test.
- [ ] Headless, API-only, or backend-plus-UI profile; long-running versus one-shot service kind and trigger; `http`, `browser_ui`, `websockets`, and WS client/auth selections.
- [ ] Backend ownership of each listener/store/queue/file/credential and its single release lifecycle.
- [ ] Browser static mode and the exact static output owner.
- [ ] Integration modes: AI/vector/diagnostics/upstream schemas independently; Telegram bot versus user and optional collection/persistence/operator requests, including bot retention/reset gap policy and update-only scope versus user-authorized historical backfill.
- [ ] One service-wide command/event versus true broker RPC selection per RabbitMQ consumer, with no command/event RPC artifacts or tests; durable acceptance store, mandatory/confirm ambiguity handling, status lookup, and per-class expiry/retry/quarantine.
- [ ] Browser session representation and authorization granularity when applicable; for signed sessions, the independent retirement ledger, allowed-key inventory and session-auth rollback floor.
- [ ] Snapshot/history/raw-payload retention requirements.
- [ ] For each durable effect, caller, queue, operator and restore replay horizons, retained identity/tombstone, body expiry and the authorized response after compaction. For each recurring job, occurrence allocator, durable cursor and missed/coalesced occurrence policy.
- [ ] Each source's deterministic order/tiebreaker, replay overlap, per-record dispositions, checkpoint rule, and separate poll liveness.
- [ ] Desired/observed state and recovery for distributed resources, including per-resource ordering/fencing, actual-content verification, controller-versus-operator repair authority, and controller reset epoch.
- [ ] Migration ownership, expand/contract compatibility ranges, rollback floor, checksums, and whether any nontransactional operation has a reviewed recovery plan.
- [ ] Operational SLOs: availability, freshness, durability, latency, and recovery.
- [ ] Backup, restore, retention, and disaster-recovery requirements.
- [ ] Every applicable item in [REVIEW-CHECKLIST.md#known-unresolved-limitations](REVIEW-CHECKLIST.md#known-unresolved-limitations), copied as a product open risk/blocker with an owner and environment or given a concrete non-applicability reason.
- [ ] Unresolved decisions blocking the next step, their owners, and whether they block local, staging, or production progress.
