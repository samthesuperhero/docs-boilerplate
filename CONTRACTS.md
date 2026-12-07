# {{PROJECT_NAME}} contracts

> Observable behavior and compatibility rules. Implementation details belong to [ARCHITECTURE.md](ARCHITECTURE.md) and [BACKEND.md](BACKEND.md). Every public code API also follows [DOCUMENTATION.md](DOCUMENTATION.md).

## 1. Runtime and protocol versioning

The backend has one root `VERSION` source file containing SemVer. Each definition-only contract package also has exactly one `VERSION`. A new runtime or contract starts at `0.1.0` unless a recorded initial-stability decision selects another valid SemVer such as `1.0.0`; setup never auto-bumps it. Packaging reads the applicable file through its dynamic-version configuration rather than maintaining a second literal current version. Nothing else is an authoritative current-version source. Deployment copies the backend value into an immutable, content-identified release; the process captures `VERSION`, source commit, and artifact ID once at startup from its resolved real release directory. An enabled `/version` returns that startup snapshot and never reads the control checkout or active-release symlink per request. A staged, deferred, failed, or rolled-back update therefore cannot misreport the running build.

Runtime SemVer:

- MAJOR: breaking behavior or public contract change;
- MINOR: backward-compatible feature;
- PATCH: backward-compatible fix.

Bump in the same change as behavior. Do not auto-bump MAJOR. Documentation-only changes do not require a runtime bump unless the project’s release policy says otherwise.

> **Caution — final review #5, N12 (unresolved):** the backend's SemVer grammar is wider than Python distribution metadata permits. A value such as `1.2.3-feature.7` can be valid SemVer but invalid for a wheel, while other prereleases normalize to a different spelling. Do not publish a backend prerelease until the allowed intersection or deterministic mapping is specified and verified against built metadata and `/version`. The independent definition-only contract grammar is unaffected.

Pre-1.0 protocol packages may deliberately use MINOR as the breaking axis to match caret constraints:

- `^1.2.3` means `>=1.2.3,<2.0.0`;
- `^0.3.1` means `>=0.3.1,<0.4.0`;
- `^0.0.3` means `>=0.0.3,<0.0.4`.

A contract `VERSION` contains exactly one SemVer 2.0.0 version with a three-component numeric core, optional prerelease, and optional build metadata. Build metadata contributes to source identity but not precedence. A dependency constraint is exactly `^` followed by that three-component version and optional prerelease; build metadata, wildcards, comparator sets, and abbreviated forms are rejected. In particular, `^0.3` is an error, not shorthand for `^0.3.0` and never a reason to choose an arbitrary patch.

A stable lower bound excludes every prerelease. A prerelease lower bound admits that numeric core's later prereleases and stable release, plus later stable releases below the caret upper bound; it does not admit prereleases of another numeric core. For example, `^1.2.3-beta.1` admits `1.2.3-beta.2` and `1.2.3`, but not `1.2.4-beta.1`. Comparison and prerelease identifiers follow SemVer 2.0.0 without locale-dependent rules.

Under the pre-1.0 policy, adding an optional field or routing key that breaks no consumer is PATCH even when it is a feature. Renaming/removing a key, changing the envelope or queue arguments, adding a required field, or changing existing semantics is a breaking MINOR. Raise a consumer’s patch floor when its code unconditionally requires a newly added artifact.

Every long-running backend, including a headless worker, has a process-local liveness/readiness contract. The reference probe is `{{APP_VENV}}/bin/python -m {{PACKAGE_NAME}} --status --socket /run/{{SERVICE_NAME}}-status.sock`; it needs no config or credential file. It is only a client: it MUST query the already-running process over that socket, never instantiate another application, request socket activation of an inactive service, open new dependency pools, load canonical operator config/credentials, or infer health from its own successful import/config parse. The companion systemd socket unit creates the socket as runtime:deployment-group `0660`; the application accepts its named inherited FD. Only the runtime identity and backend deployer can connect, while an unrelated account is denied.

The status result identifies `service`, `artifact_id`, `activation_id`, `config_generation`, non-secret runtime `credential_generations`, `instance_id`, and `pid`, plus `live`, `ready`, and safe per-capability check results. Liveness means that the running main process responds and its supervision/event loop is functional; readiness separately means that this instance can perform its selected work and is not stopping. A dependency can make an otherwise live process unready without justifying a restart loop. The command exits 0 only for a live and ready response, otherwise nonzero with bounded timeout and no secrets. Deployment also matches the returned PID/instance to the intended systemd invocation and the artifact/activation/config/credential generations to the intended immutable release and activation directory. PID existence, `systemctl active`, a successful `--check`, a fresh CLI self-test, or a healthy peer is not a readiness result.

A one-shot CLI/job declares a manual, timer or path trigger, literal launcher argv and an authoritative durable receipt store. Installation verifies the selected immutable executable, final config/credentials, unit/argv and trigger without dispatching a business operation. A selected first installation awaiting its first authorized invocation reports exactly `installed, awaiting first run`. A newly selected update with no matching receipt reports exactly `updated, awaiting first run`, including when an older release has receipts. An intact rerun preserves the same outcome. Trigger enablement, installed selection and verified business outcomes have separate records. A receipt belongs to the release/activation and attempt that actually ran. Verification reads it. A synthetic canary requires separate authorization and its own stable synthetic identity.

### Logical occurrences for one-shot jobs

The allocator assigns a stable `occurrence_id` within the authorized caller/scheduler namespace. Persist its mapping to the durable internal request/logical-effect ID before dispatch. Each execution or recovery claim has a fresh `attempt_id`. A systemd invocation ID or PID identifies an attempt only. A retry across release or process changes uses the original occurrence and logical-step effect key. Reconcile an uncertain external effect before any irreversible retry.

- **Timer.** The scheduler/launcher owns the reviewed, versioned `schedule_id` (calendar and time-zone policy included). Derive `occurrence_id` by canonical encoding of that ID and the resolved nominal scheduled instant in UTC. Literal argv selects the schedule. On a wake-up enumerate due instants from its durable cursor. Atomically record each occurrence plus recoverable pending request, or its declared skipped/coalesced disposition, before advancing the cursor past it. Use a uniqueness constraint or equivalent atomic primitive across concurrent wake-ups. Bound the number handled per pass and durably resume the remainder. Actual start time, jitter and reboot do not change a nominal identity.
- **Catch-up.** Declare `Persistent=`, `AccuracySec=`, randomized delay, overlap/long-running jobs and the catch-up/coalescing policy. A single wake-up can represent several missed firings. For coalescing, durably map the covered nominal instants to their representative occurrence. Define DST gaps/folds, forward/backward clock jumps and schedule revision cutovers. Give old and new calendar versions disjoint effective intervals. Reconciliation after a restart first consults recorded occurrences and unfinished requests.
- **Manual.** An independent run-now request supplies a new operator-scoped occurrence key. An authorized retry names the original occurrence and reconciles its request/receipt.
- **Path.** Treat filesystem notifications as wake-ups. Identify work by a stable source-event ID or by an explicitly persisted coalescing window with defined membership and closure. If no stable identity can be allocated before dispatch, document the weaker delivery guarantee.

The receipt names occurrence, internal logical request, actual attempt, executing artifact/activation, authorized target and terminal outcome. Store a receipt or a recoverable unknown state when completion is ambiguous. Retain occurrence deduplication according to the durable replay contract below. Verify first-slice synthetic success and failure separately.

### Shared replacements and durable replay

For a resource shared by multiple writers, reads return its durable revision. A full replacement through HTTP, CLI or a broker carries the `expected_revision` observed by that editor. Bind this precondition into the canonical request identity. By default a fresh write with a stale base fails with `revision_conflict` (HTTP 409). An HTTP contract using a strong ETag and `If-Match` uses strong comparison and HTTP 412 for a failed precondition. Document the missing-precondition error. Field-level merge requires defined rules for each affected field. Last-writer-wins replacement requires an explicit product decision accepting lost edits.

At the authoritative write boundary, freshly authorize the actor and target. In one transaction serialize the scoped key lookup, compare the base revision, allocate the next resource revision and desired generation where applicable, apply the mutation and commit its accepted outcome or outbox intent. A concurrent claim of the same scoped key is resolved from the committed record. For an existing key compare operation, target and canonical input including the original base. An authorized identical retry receives the recorded result or its documented expired-body response. Changed input returns `idempotency_conflict` (HTTP 409). Evaluate a new write's precondition only after the replay lookup. A stale or missing required precondition allocates no generation, schedules no effect and changes no resource.

> **Caution — final review #5, N16 (unresolved):** this protocol serializes edits to an existing shared resource, not competing creates governed by a cross-row/cross-actor limit. Distinct valid keys can still create two reservations for one last slot. Define the shared invariant's authoritative constraint/conditional capacity write/serializable retry boundary and the loser's result; do not infer that guarantee from atomic per-request commits.

For each durable effect, declare the allowed replay sources and maximum ages for caller retries, outbox/inbox recovery, queued and dead-lettered messages, delayed retries, authorized operator redrives and backup/restore. Record the result-body lifetime independently. For no-expiry work retain a minimal terminal tombstone indefinitely in the authoritative store. It carries the scoped caller/tenant/namespace/key identity, operation, target, canonical input identity, internal request/logical-effect ID, terminal status, safe timestamps and an optional result reference. Use protected opaque identifiers or fingerprints where appropriate. Exclude credentials and raw result bodies. Pending or uncertain work retains its recoverable intent.

Compact the result body atomically while preserving the unique replay identity. Authorized status lookup still returns the terminal summary. An authorized identical retry whose body expired returns `result_expired` (HTTP 410 where applicable) without re-execution. A changed request under that key still conflicts. A finite identity-retention horizon requires a bound on **every** replay source and an enforceable expired-key marker or authenticated expiry evidence tied to that operation/key. A late request receives `replay_expired` before execution. A free-form caller key with no verifiable age cannot safely become fresh through cleanup alone.

After a restore, reconcile restored requests, retained deliveries, tombstones and externally committed effects before reopening affected intake. If the restore predates an effect, use independent durable evidence or the target's authoritative same-key result to reconstruct its disposition. Hold unresolved work for reconciliation. An absent row in a restored backup cannot authorize a second irreversible effect.

> **Caution — final review #5, N07 (unresolved):** this restore rule does not itself preserve browser SID revocations, account epochs, or signed-key retirements absent from every restored copy. Apply the safe-denial/intake-blocking recovery in [SECURITY.md](SECURITY.md); a syntactically valid old credential must not become authoritative merely because restored stores agree.

## 2. Definition-only contract packages

Use a top-level definition-only package for each shared protocol that has independent consumers:

```text
contract-queue-broker/
├── VERSION
├── README.md
├── topology.toml
└── schemas or typed models
contract-http-api/
contract-websocket-api/
```

A contract package has no OS user, systemd unit, port, or process. This document owns common compatibility and vendoring policy. Within the package, the reviewed human protocol definition owns behavioral semantics, while versioned schemas/topology/typed models are the sole machine-enforceable wire definitions; the README explains payloads, examples, compatibility, and rollout. These are complementary roles, not alternative definitions to select by timestamp or convenience. A disagreement makes the package invalid until one reviewed change reconciles both. `VERSION` is the only contract release version; a consumer manifest cannot override it.

A consumer declares an immutable source and destination for each package:

```toml
[contract-queue-broker]
source_type = "git"
source = "https://git.example.invalid/contracts/queue-broker.git"
revision = "0123456789abcdef0123456789abcdef01234567"
version = "^0.3.1"
target = "src/{{PACKAGE_NAME}}/_contracts/queue-broker"
tree_algorithm = "contract-tree-v1"
artifact_sha256 = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
```

The source mapping is per consumer and package; never infer it from the application's repository URL or an incidental sibling checkout. A Git source requires a full reviewed commit ID and may name a safe relative package directory within that repository. A branch, tag, or `HEAD` alone is not immutable. An explicitly selected `source_type="path"` resolves from the manifest's declared base with symlink-aware containment and records the resolved source identity. Fetch/materialize only the mapped package, then verify its `VERSION`, constraint, source revision, and complete content before use.

`tree_algorithm` selects the explicitly versioned `contract-tree-v1` algorithm and `artifact_sha256` is its expected whole-package tree identity, not merely a version stamp. The `contract-tree-v1` manifest is an object with `algorithm="contract-tree-v1"` and a `files` array containing every regular file's normalized relative `path`, integer byte `size`, and exact-byte `sha256`, sorted by path. Encode that object with JSON Canonicalization Scheme (RFC 8785) and take SHA-256 of the resulting UTF-8 bytes; the stamp containing this digest is the only excluded file. Symlinks, special files, duplicate normalized paths, and case/Unicode collisions are invalid. Required schemas, topology, typed models, `VERSION`, README, and every other package file are covered; known-answer tests pin the canonicalization.

Install and update MUST:

1. Parse the manifest, source mapping, constraint, and every contract `VERSION` with clear errors; reject `^0.3` and all unsupported grammar before mutation.
2. Materialize the exact immutable source and check the complete caret/prerelease rule plus expected tree digest before copying.
3. The one dedicated vendor root is `src/{{PACKAGE_NAME}}/_contracts` beneath the staged service source root. Resolve each target against that root and require a strict descendant such as the example above. Reject empty/`.`/absolute/escaping/symlink targets, the vendor root itself, service-root ancestors/equality, and any target that equals/contains another managed target. Also reject collisions with source trees outside the vendor root, virtualenvs, frontend output, config, release metadata, and other reserved trees. Containment beneath the dedicated vendor root is required, not treated as forbidden overlap.
4. On every invocation, recompute and compare the complete vendored tree and parsed required artifacts. Skip only when source identity, `VERSION`, tree digest, file inventory, and every required schema/parser check all match. An intact stamp with a missing, extra, corrupt, or unparsable file never causes a skip.
5. Rebuild a mismatched tree only in the new staged release and atomically replace that staged target after complete validation; never patch the active release or delete an unmanaged tree.
6. Keep vendored copies gitignored and uncommitted, and record the source revision, `VERSION`, manifest, and tree digest in the consumer's release identity.
7. Record changed contracts as restart reasons.

The unprivileged `scripts/dev.py contracts sync` command implements the same immutable-source, version, digest, containment, and parser verification for a clean local checkout. It writes only the declared gitignored vendor targets, requires no production installer or host credential, runs before editable installation/tests/startup, and is a successful no-op only when no contracts are selected or every intact target matches. Production performs the equivalent synchronization into a new staged source before building any wheel or contract-generated frontend output.

All vendored regular files beneath the owning package are included as wheel package data; Python parser/builders/models use normal package imports and non-code schemas/topology use `importlib.resources` anchored at that package. Runtime resolves neither the checkout nor `current` and never depends on process working directory. After installation, verify required modules/resources from the wheel in a neutral directory with checkout access removed. A missing or malformed installed contract is fatal; it never activates an in-code fallback copy. Queue names, bindings, arguments, routing keys, token algorithms, and payload mappings are not mirrored in consumers.

Shared non-protocol runtime code is package-installed, not vendored. Upstream third-party schemas/reference documents have separate constraints and provenance; they are not silently treated as internal service contracts.

## 3. Configuration contract

Non-secret backend config has a canonical operator/lifecycle INI at `{{CONFIG_DIR}}/{{SERVICE_NAME}}.ini`. A running production process instead reads the immutable `{{CONFIG_DIR}}/activations/<activation-id>/{{SERVICE_NAME}}.ini` named by its unit and loads credentials only from that activation's literal `--secret-dir`; the canonical files are never implicit runtime fallbacks. The backend package, environment prefix, database identity, config filename, secrets, and unit derive from `{{SERVICE_NAME}}`; the shared project slug is not a service identity. INI files are world-readable under the reference profile and therefore contain no secrets.

Precedence, low to high:

1. built-in defaults;
2. literal INI values with interpolation disabled;
3. non-secret environment overrides named `{{ENV_PREFIX}}_<SECTION>__<KEY>`.

`__` separates section and key. Section punctuation that is part of a documented name remains literal. Empty section/key environment components are ignored. Bare `%` is data. Secrets are loaded only from role-named secret files described in [SECURITY.md](SECURITY.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

A file that exists but cannot be decoded/parsed raises a labelled config error and exits `EX_CONFIG` (78). `--check` validates without starting. A bad optional scalar may fall back to its documented in-code default with one warning only when that key is explicitly tolerant; missing required values and malformed files fail closed.

`config.example.ini` documents every supported key, default, unit, range, and safety consequence. Deployment merges keys without replacing host values; it never merges secret values. See [DEPLOYMENT.md](DEPLOYMENT.md).

> **Caution — final review #5, N02 (unresolved):** this precedence contract lets environment values override the generation INI, while deployment activation identity does not include supported systemd `Environment`/`EnvironmentFile` drop-ins and final-path validation uses a clean environment. Production must either prohibit those application overrides or resolve them into the immutable identified configuration used by both validation and execution; otherwise identical activation IDs can have different behavior.

## 4. Logs and errors

Normal service logs are one JSON object per line to stdout, captured by journald:

```json
{"ts":"2026-01-01T00:00:00+00:00","level":"INFO","logger":"example.module","service":"example-service","msg":"request_completed","request_id":"...","exc":null}
```

Required fields are timestamp in UTC, level, logger, service, and message/event; structured context and exception information are optional. The default level is {{LOG_LEVEL}}. An unknown configured level falls back to INFO with one warning. Secret values, credential-bearing URLs, raw auth payloads, and unredacted driver URLs never enter this stream. Optional diagnostic files follow [INTEGRATIONS.md](INTEGRATIONS.md).

Non-2xx JSON responses use:

```json
{"error":{"code":"invalid_request","message":"The request could not be processed.","details":{}}}
```

`code` is stable and machine-readable; `message` is safe for humans; `details` contains optional non-secret structured context. Do not expose raw tracebacks, SQL, driver names with credentials, or internal host paths. Application and managed-proxy error responses carry `Content-Type: application/json` and the status appropriate to the failure. A client cannot assume that every intermediary honors this contract: it checks status and media type before parsing, handles an unparseable or wrong-type body without exposing it, and produces the safe transport failure defined in [FRONTEND.md](FRONTEND.md) when a browser client is present.

Use status semantics consistently:

| Status | Meaning |
| --- | --- |
| 400 | Malformed syntax/value or intentionally indistinguishable invalid resource selector |
| 401 | Missing/expired/invalid authentication |
| 403 | Authenticated but not allowed, unless anti-enumeration policy deliberately uses 400/404 |
| 404 | Unknown resource under the disclosure policy |
| 409 | State/version conflict |
| 410 | Retained durable request with an expired result body (`result_expired`) on identical retry |
| 412 | Failed strong `If-Match` precondition when the resource uses HTTP conditional writes |
| 422 | Syntactically valid request that fails domain validation, when distinguished from 400 |
| 429 | Rate limit or explicit overload |
| 500 | Unexpected internal fault, logged without leaking details |
| 503 | Required dependency temporarily unavailable or not ready |

Choose anti-enumeration behavior per resource and apply it identically in HTTP and WebSocket handshake. Do not improvise status mappings per handler.

## 5. HTTP surface

This section applies only with `http=true`. The backend listener exposes:

<!-- guard:contracts-backend-http-health -->
- `GET /health`: cheap unauthenticated readiness of this exact backend listener and running instance. Ready returns 200 with `{"status":"ok","service":"{{SERVICE_NAME}}","artifact_id":"<startup-captured artifact ID>","instance_id":"<startup-generated instance ID>"}`. Any degraded, unready, or stopping state returns mandatory 503, retains instance identity, uses `"status":"degraded"`, and includes standard error code `not_ready` with only non-secret dependency details. Malformed/wrong-identity/timeout/connection failure is a failed probe.
- `GET /version`: `{"service":"{{SERVICE_NAME}}","version":"<startup-captured VERSION>","git_sha":"<startup-captured source sha>","artifact_id":"<startup-captured artifact ID>","instance_id":"<same instance ID as health>"}`.
<!-- endguard:contracts-backend-http-health -->

Version/artifact/instance values are illustrative placeholder text, not duplicated current state. The status IPC in section 1 independently checks process liveness and readiness; HTTP health does not replace that check during activation. Headless job/CLI profiles omit this HTTP surface rather than adding HTTP solely for completion evidence.

Application endpoints live below {{API_PREFIX}}. Only the exact bare prefix and paths below the prefix followed by `/` belong to the API. The bare prefix is not redirected to a UI route: proxy it only if the application explicitly declares that route, otherwise return a 404 JSON `unknown_route` error. A lookalike such as `/apiary` does not inherit API handling merely from a string prefix. Non-API routes never receive the API error/fallback behavior accidentally. Define for each route:

- Method/path, success status and schema, content type, authentication and authorization;
- Every path/query/body field, type, range, unit, default, null/absent semantics;
- Pagination and deterministic order with a unique tiebreaker;
- Scoped retry-key behavior, replay/result lifetimes, and the base-revision precondition for shared replacements;
- Error codes/statuses and dependency behavior;
- A realistic success and error example.

For every state-changing operation with a caller-supplied retry/idempotency key, scope the key by authenticated caller/tenant and a contract-defined key namespace; never look it up by literal key alone. Bind the accepted record to operation, target, and canonical payload identity. After fresh authentication/authorization, an identical retry returns its recorded outcome or `result_expired` under section 1; changed operation/target/payload under the same scoped key returns `409 idempotency_conflict` without mutation. Equal literal keys from different callers are independent and cannot disclose or suppress each other's requests or results.

Browser authentication routes may be `POST /login`, `POST /logout`, and `GET /me` below the API prefix when `browser_ui=true`. Every route except explicitly public metadata/login requires its documented authentication and authorization. Browser routes use the backend’s selected session model; API-only profiles choose an explicit non-browser credential contract and acquire no cookie signing key/store by default. State-changing cookie-authenticated requests require CSRF protection appropriate to the cookie policy. `POST /logout` durably revokes the presented session ID before returning success and clearing the cookie; deleting only the browser copy is not logout. Later use of another copy receives 401, and existing sockets follow the revocation deadline in [SECURITY.md](SECURITY.md).

Bind numeric identifiers before driver use and reject overflow. Dates include their calendar timezone and inclusive/exclusive boundary. Month-grained queries use documented whole-month overlap rather than pretending to split a month. Store/transmit instants in UTC and use {{TIMEZONE}} only for documented presentation/calendar behavior.

Binary exports are explicit exceptions to JSON success. They specify content type, disposition, streaming/memory bound, and authorization; application and managed-proxy errors remain JSON. An uncontrolled intermediary can still return HTML or an empty body, so the client normalizes that result by status/media type instead of attempting JSON parsing. A 2xx download with the wrong success media type is also an error. CPU/blocking export generation runs off the event loop.

## 6. WebSocket surface

When `websockets=true`, `GET {{WS_PATH}}` belongs to backend `http=true`; no WS-only combination creates a listener implicitly. The endpoint uses:

```json
{"v":1,"type":"heartbeat","id":"01...","ts":"2026-01-01T00:00:00+00:00","payload":{}}
```

The envelope is versioned and self-describing. Application errors may use `type:"error"` with the standard error object as payload. Authentication and scope authorization happen before upgrade; an invalid handshake returns the documented HTTP error without an upgraded socket.

Select `websockets.client_mode` explicitly in the resolved profile; no inactive public-origin value is consulted:

<!-- guard:contracts-browser-ws -->
- **`browser_cookie`:** requires `browser_ui` and the backend browser session. The permitted Origin set is exactly `{{PUBLIC_BASE_URL}}` including scheme, host, and effective port. Compare the parsed serialized Origin exactly; wildcard, substring, and `null` acceptance are not defaults. Require a present allowed Origin and reject absent/`null`/denied origins with 403 before upgrade.
<!-- endguard:contracts-browser-ws -->
<!-- guard:contracts-native-ws -->
- **`native_bearer`:** requires an `Authorization: Bearer` credential loaded from the backend’s `{{WS_AUTH_TOKEN_KIND}}` secret and authorizes the requested scope before upgrade. It never derives, prompts for, or defaults to a public browser origin. Origin is absent on the canonical native handshake; a present Origin, including `null`, is rejected with 403 unless a separately reviewed native-origin allowlist explicitly admits it. Cookie authentication is not accepted in this mode. When `browser_ui` is independently selected, the UI keeps its own HTTP origin but must contain no WebSocket client or route; this mode supplies native clients only.
<!-- endguard:contracts-native-ws -->

Origin is never authentication. A browser-cookie handshake cannot use the native absent-Origin exception, and a native handshake cannot use a cookie instead of its bearer credential. The effective client IP follows the trusted-ingress rule in [SECURITY.md](SECURITY.md).

> **Caution — final review #5, N03 (unresolved):** the native bearer contract does not identify the authority consulted after external retirement or code rollback. A local comparison against an old activation can resurrect the retired token. Define the rollback-independent local eligibility floor or fresh issuer verification/cache/unavailable behavior before claiming rotation recovery.

The reference transport bounds are an inbound frame of 16 KiB, a reassembled inbound message of 64 KiB and at most 16 fragments, an encoded outbound application message of 256 KiB, and a per-connection application send queue of 128 messages or 1 MiB, whichever is reached first. A single send waits at most 5 seconds. Larger snapshots use bounded pages/chunks under the same revision protocol; compression is disabled unless its own memory/expanded-size bound is configured. Oversized input closes with 1009. A slow/overflowed connection closes with 1013 rather than growing without limit or silently dropping state updates; heartbeat/control handling has a small reserved budget and cannot be starved by application messages. Instantiated values may differ only through explicit bounded contract/config entries.

> **Caution — final review #5, N13 (unresolved):** the locked aiohttp adapter does not expose independent enforcement for all three inbound limits; `max_msg_size` covers reassembled messages, not individual frames or fragment count. Identify the supported enforcement layer for each promise or narrow this contract, set compression explicitly, and exercise frame/message/fragment boundaries independently.

Each subscription scope has an epoch and a totally ordered revision cursor. Revisions need not be numerically contiguous: every delta carries `base_revision` and `revision`, forming an explicit chain, plus its `stream_id`. For an initial snapshot or gap recovery, the server atomically establishes snapshot revision R and starts buffering later deltas before reading the snapshot (using MVCC, a state lock, or an equivalent boundary). It sends `snapshot_started` with the new stream ID/epoch/R, the snapshot at R, the buffered deltas whose chain begins at R, and finally `ready`. A delta concurrent with snapshot construction is therefore neither lost nor applied early. An HTTP snapshot variant supplies that server-issued stream ID and R and serves exactly that revision or fails with 409 `revision_unavailable`; independently fetching “current” HTTP state and merging arbitrary socket deltas is forbidden.

> **Caution — final review #5, N04 (unresolved):** MVCC and a maximum visible sequence do not by themselves bound late visibility. A lower-ID transaction can commit after a snapshot/cursor passes a higher ID. SQL-backed implementations need the commit-visibility/reconciliation guarantee in [DATABASE-SETUP.md](DATABASE-SETUP.md), with an out-of-order commit acceptance case; numeric revision ordering alone is insufficient.

A reconnect supplies the last applied epoch/revision through a scoped resume token. The server reauthorizes the scope and replays retained deltas when their base chain matches; otherwise it performs a full snapshot. The client discards duplicates and never applies a delta whose base differs from its last applied revision. A wrong epoch/scope, missing link, out-of-order frame, buffer overflow, or expired snapshot invalidates the partial stream and triggers a bounded full resynchronization. The view is not marked current until `ready`. An epoch reset requires a fresh snapshot rather than comparing old and new numeric revisions.

Define heartbeat cadence {{HEARTBEAT_INTERVAL_SECONDS}}, ping/pong responsibility, subscription scope, per-frame rate/concurrency limits, reconnect behavior, and revocation policy. Scope fixed at handshake applies to every later frame, not only the first; reconnect to change it. The server closes sockets on shutdown and within the session/grant revocation deadline in [SECURITY.md](SECURITY.md). When `browser_ui=true`, client behavior—including deliberate-close generation guards—is in [FRONTEND.md](FRONTEND.md); otherwise remove that browser-client reference and test the actual WS consumer instead.

## 7. Broker message envelope

When RabbitMQ is enabled, JSON messages use a versioned envelope:

```json
{"v":1,"type":"resource.apply","id":"unique-message-id","ts":"2026-01-01T00:00:00+00:00","payload":{},"correlation_id":"optional-rpc-correlation","reply_to":"optional.rpc.route"}
```

Absent optional fields are omitted. AMQP `message_id`, `correlation_id`, `reply_to`, `timestamp`, `content_type=application/json`, and schema-version header mirror the envelope where present. The body remains self-describing for logging/replay, but logs redact payload secrets.

> **Caution — final review #5, R1-40/A06 (partial, unresolved):** this mixed example survives command/event rendering with RPC fields, while RPC rendering can retain command/event-only prose. Do not treat it as a valid fixture for both styles. Produce an actual selected-style envelope and assert required/forbidden fields in encoded bytes; `command_event` must contain neither `correlation_id` nor `reply_to`.

Select `rabbitmq.interaction_style` once per service in the manifest: `command_event` (default) or `rpc`. Every broker flow in that service uses this one style; the reference supports no per-flow override. Command/event creates no `reply_to`, reply queue, RPC adapter, or RPC test obligation. RPC correlates bounded caller waits and creates its transient reply topology only for operations that actually wait; fire-and-forget has no reply queue. First define acceptance; a queue declaration, publish call, or consumer response is not by itself acceptance:

- **Durably accepted request:** the producer and caller share a caller-known idempotency key scoped by authenticated caller/tenant plus a contract-defined key namespace; key-only lookup is invalid. The owned durable store commits the scoped key, internal `request_id`, authorized operation, target, canonical payload identity, and `pending` state before the API/operator call returns accepted. A retry is handled only after fresh caller authentication/authorization: identical operation/target/payload returns the recorded outcome or section 1's `result_expired` after body compaction, while changed inputs under the same scoped key return `409 idempotency_conflict` without mutation. The same literal key from another caller is independent and cannot disclose or suppress this request. A broker notification or outbox row may follow, but loss of that notification is recoverable by periodic drain. The caller can query status in the same scope after any timeout, disconnect, or restart. For a DB-backed command, the same database transaction commits domain effects, request disposition, and final result; publishing the result and acknowledging the broker message happen only after that commit.
- **Transient RPC attempt:** the caller receives no durable-acceptance promise. It supplies a scoped idempotency key where effects matter, waits for a bounded period, and treats timeout/disconnection as `unknown`, not as proof of failure or non-execution. Late replies are discarded safely; retry/status reconciliation uses the stable scoped key.
- **Malformed transport message:** if no valid `request_id`/correlation identity or reply route can be decoded, no consumer can send a correlated domain response. Record a durable, observable rejection/quarantine using the broker message ID and a protected payload/quarantine reference where available; never invent a request ID, ack and lose the evidence, expose payload contents in logs, or promise a reply that cannot be addressed.

The styles then behave as follows:

- **Command/event:** payload `request_id` correlates the durable domain request and its response events; `correlation_id`/`reply_to` and reply queues are absent. Every durably accepted request eventually reaches `succeeded`, `failed`, or `quarantined`, or remains explicitly `pending`/`retry_scheduled` with its status discoverable. A failure has a stable reason such as `unroutable`, `invalid`, or contract-authorized `expired`; quarantine retains a recoverable operator action. Unknown selectors or malformed fields with a valid request ID produce a stored failure and correlated failure event. Every publication also has a unique `publish_attempt_id`; a mandatory return records `unroutable` against that attempt only. It must not mark the durable request failed while any earlier attempt is ambiguous or a consumer may hold its result. Reconcile earlier delivery/consumer state and use terminal compare-and-swap so a late attempt outcome cannot overwrite completion.
- **RPC:** only for the service-wide RPC selection, envelope/AMQP `correlation_id`/`reply_to` correlate the bounded caller wait. A reply timeout does not cancel already accepted domain effects. Fire-and-forget variants omit reply topology and use the same durable request/result store and periodic recovery as command/event flows.

Producer mandatory returns and publisher confirms, durable outbox/inbox recovery, and poison handling are specified in [RABBITMQ.md](RABBITMQ.md). A confirm means the exchange accepted responsibility for routing; it does not prove that a queue or consumer received the message. Status lookup is authoritative after an ambiguous publish, caller wait, consumer crash, or missing reply.

Do not duplicate competing IDs in one flow without defining their distinct purposes. Human-in-the-loop cancellation may have a durable `request_id` even in a system that also uses RPC elsewhere.

## 8. Typed payload and compatibility rules

Maintain a type-to-payload registry and shared serialization implementation. Test every registered type through encode → JSON → parse → typed decode.

- Add optional fields for forward compatibility; old readers ignore unknown object fields where safe.
- Required fields, renamed enums, changed units, and changed meaning are breaking.
- Omitted means not supplied; explicit null means cleared/unknown only where documented; false and zero are real values.
- Tri-state fields use absent/unknown, explicit true, and explicit false without decoding absence into false.
- Unknown enum/type handling is explicit: reject safely, route to an error, or preserve raw; never silently execute a default command.
- Payload validation reports schema paths, property names, and counts, not secret values.
- Derived tokens, canonical serialization, and content hashes have known-answer vectors in every vendored consumer test suite.

A content hash used for identity or drift names its algorithm version and canonicalization (encoding, Unicode normalization, whitespace, field order, absent fields). Once persisted, that algorithm is frozen; changes use a new version and migration strategy.

## 9. External response schemas

Validate only claims supported by reliable schemas/captures. Select response schemas by status plus discriminator where one status has several shapes. Do not strict-validate optional upstream fields that legitimate minimal responses omit; guaranteed false alarms train operators to ignore real drift.

Schema drift diagnostics are actionable and non-blocking unless the contract explicitly requires fail-closed validation. Validation exceptions must not quote secret payload values. Cross-file references use a canonical registry with explicit direct dependencies.

## 10. Change rollout checklist

Before merging a contract change:

- Classify breaking versus additive and update `VERSION` plus consumer floors.
- Update schemas, typed models, topology, examples, and human docs together.
- Add round-trip, unknown-field, false/null/absence, and failure-response tests.
- State migration order for old/new producers and consumers.
- Re-vendor and restart affected consumers through the normal deployment path.
- Verify one real old/new compatibility path where the rollout permits mixed versions.

> **Caution — final review #5, A14 (unresolved):** successful old/new asset loading is not business-protocol compatibility. For browser releases retained across upgrade/rollback, define the supported client/server window or a pre-write version check with input-preserving refresh. Exercise an actual mutation by client A after upgrade and client B after rollback, preserving idempotency and unsaved input.
