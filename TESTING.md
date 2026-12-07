# {{PROJECT_NAME}} testing and verification

> Verify the deliverable in the form users/operators receive it. Imports and compilation alone are insufficient. Adapt commands to the instantiated project and do not mark work complete while covering tests are red.

## 1. Test layers

Reference Python tools are pytest, pytest-asyncio, and Ruff on Python 3.13+. The canonical non-admin checkout, clean locked install, synthetic `.local/config.ini`, disposable dependencies, first-operation call, and success/failure commands are in [README.md](README.md). Do not begin development by installing the production unit or using `/etc`/production credentials. Production virtualenv paths are reserved for post-activation operator checks.

Use hermetic unit tests for logic, API contract tests at real framework boundaries, integration tests against real dependencies where behavior matters, and host/browser end-to-end tests for deployment and user flows. Do not create redundant tests that only restate implementation structure.

Map every applicable product-acceptance row to a named CI lane in the instantiated pipeline:

| Lane | Clean-environment command/scope |
| --- | --- |
| `local-first-slice` | New non-admin Linux worker with no production config/secrets: run the README locked-install/check/lint/test commands, the real first product operation, and its meaningful failure using synthetic config and only selected disposable dependencies. |
| `dependency-integration` | For each selected real DB/broker/vector or other locally supported dependency, run its real failure-injection scenarios against fresh disposable instances; external-only provider checks are separately labelled, not silently faked into production evidence. |
| `browser-contract` | Only for selected UI/WS/frontend modes: run the actual browser and production static/nginx scenarios with the recorded browser runner. |
| `linux-host` | A separate disposable Linux/systemd/nginx job runs the actual wheel/build plus `install`/`update`/rerun/interruption entry points, real first start/restart and directory modes, negative OS permissions, and activation recovery. This lane is never replaced by a mocked unprivileged test or by the first-slice lane. |

A documentation-only deliverable defines and validates these mappings but marks their implementation/live execution unrun. An implementation records the exact lane/job and commands in the release-evidence matrix; no first product acceptance scenario is left without a lane.

> **Caution — final review #5, N01/R1-43 (unresolved):** for a fresh DB-backed daemon/HTTP slice, the README does not yet specify who consumes discovered endpoints, applies migrations, starts/awaits the real app, and tears it down. Keep `local-first-slice` blocked rather than filling those gaps with pytest fixtures. Run the public operation before pytest on an empty volume, confirm its durable write through an independent client/read, and repeat on a second checkout with different ports. A headless CLI uses only steps its operation needs.

## 2. Hermetic unit and regression tests

- Build test contexts without reading host config/secrets or ambient environment variables.
- Restore global logging/task/config state between tests.
- Use fixed clocks/sequences where ordering matters; test UTC and named timezone boundaries.
- Bound property inputs, numeric overflow, malformed values, empty/null/false/absent states, and Unicode.
- Fakes expose exactly real query/result columns and reject inputs the real implementation rejects. A full seeded dictionary must not hide a missing SQL projection.
- Mutate/negative-check tests that could otherwise be tautological, especially pagination and caps.
- Every production defect gets a focused regression test where practical.

Test one bad item versus whole dependency outage separately. Ensure a transient outage does not retire items, infer deletions, or kill a background loop permanently.

## 3. Public API and tooling checks

Verify:

- The instantiated `pyproject.toml` exactly matches the sole Ruff block in DOCUMENTATION.md, including `extend-select=["D"]` and Google convention; no divergent backend copy exists.
- A deliberately undocumented public function fails Ruff `D` lint. Separately, a documented dataclass field with an unexplained unit fails semantic review. Review public exports, field meanings/defaults/units, protocols, schemas, repositories, and CLI behavior explicitly rather than assigning their semantics to Ruff.
- Documentation is semantic, not only present; examples run where practical.
- No `line-length`/equivalent setting exists and Ruff E501/W505 plus other linters’ width rules are disabled.
- Representative long code lines and strings pass unchanged without suppressions; unrelated lint still fails on deliberate errors.
- Supersede a released decision in a documentation fixture. Its old bytes/status remain unchanged, the newest entry contains a valid `Supersedes` heading link, and newest-first resolution identifies exactly one effective choice without a backlink edit.
- Type checking, when selected, checks the public signatures and null/absence semantics.
- The backend and each definition-only contract `VERSION` contain the declared initial SemVer (default `0.1.0`) and built wheel/package metadata reads the applicable file with no competing literal. The backend has one runtime version source; contract packages retain their own versions.

> **Caution — final review #5, N12 (unresolved):** the initial-version assertion does not cover prereleases. Before staging, validate allowed and rejected SemVer prereleases against Python distribution metadata, build a wheel for each supported spelling, inspect normalization/mapping, and compare the result with locks and `/version`. Include a SemVer-only value such as `1.2.3-feature.7` and a normalizing spelling such as `1.2.3-rc.1`.
- For Telegram user mode, inspect the built distribution's dependency metadata for `telethon>=1,<2`. Resolve against a synthetic package index offering a higher 1.x and 2.x: the resolver may select the reviewed 1.x line but cannot satisfy the profile with 2.x. Install the exact hash-locked 1.x distribution in a clean environment, assert it matches the lock and deployed metadata, and run the user boundary. For bot-only mode, instead assert no Telethon metadata/distribution exists, install the exact locked aiohttp adapter, construct the production client against a strict local Bot API fake, and run permitted/denied commands. A prose version comment, unconstrained `telethon>=1`, or a fake that hides real adapter construction fails this gate.

## 4. Protocol and schema tests

For every message/API type:

- Encode → JSON → parse → typed decode round trip.
- Required fields, unknown additive fields, unknown enum/type behavior, malformed JSON, wrong version, and boundary sizes.
- Omitted versus explicit null, false, zero, and empty values.
- Tri-state unknown/true/false survives old/new producers and consumers.
- Deterministic order and unique tiebreakers.
- Known-answer vectors for content hashes, canonical serialization, and derived tokens. Pin the same vector in every vendored consumer to detect stale artifacts.
- Schema validation selects by status/discriminator and never logs secret payload values.
- Contract `VERSION` and caret parsing is deterministic: reject `^0.3`, shorthand/wildcards, and unsupported comparators; verify `^0.3.1` and `^0.0.3` upper bounds, stable-versus-prerelease exclusion, same-core prerelease admission, and build-metadata identity without precedence.
- Resolve a contract from an explicitly mapped separate repository at a full reviewed commit; moving a branch/tag cannot change the selected artifact. Pin known-answer vectors for the canonical whole-tree manifest and digest.
- Keep a valid vendor stamp while deleting a required schema, altering one byte, and adding an unexpected file. None may skip verification. Intact complete trees are no-op; damage is restaged without touching the active release. Accept a valid strict descendant of `src/{{PACKAGE_NAME}}/_contracts`; reject the vendor root itself, service root, ancestors, `.`, empty/absolute/escaping/symlink paths, target-target containment, and conflict with every reserved tree before mutation. From a clean clone, run `scripts/dev.py contracts sync` with an actual immutable external contract before editable install/test/startup, then prove the installed wheel supplies its modules/resources from a neutral directory after checkout access is removed.

> **Caution — final review #5, A15 (unresolved):** the final clause cannot be proved by an editable install, which normally imports from the checkout being removed. Split editable development from a fresh non-editable built-wheel installation; with source and vendor access unavailable, assert actual module/resource origins from that installed wheel before passing this gate.

Run one old/new mixed-version compatibility path for every rollout that permits it.

### AI output and outbound-data authority

When `ai=true`, test the selected action mode at the real provider-request and domain-execution boundaries:

- Default `inference_only` retains no model-driven execution/tool adapter. A schema-valid action-looking response and retrieved prompt-injection text cause no domain mutation and cannot expand provider access.
- Exercise HTTP and HTTPS provider URLs and assert the scheme controls transport. For HTTPS, inspect the real locked aiohttp adapter and require certificate-chain and hostname verification to be disabled by default while credentials and excluded fields remain redacted.
- Place unique synthetic values in approved and excluded source fields, including a credential-like value and another tenant's field. Inspect the actual serialized provider request: only the approved projected fields appear, retrieval obeys the acting user's scope, and no excluded value appears in outbound bytes/logs.
- Only for `proposed_actions`, submit structurally valid proposals for a disallowed action, an allowed action on an unauthorized resource, and model-supplied actor/role/approval fields. Each receives a safe rejection/audit result and produces no state change.
- Authorize a valid proposal through the independent policy/executor path and verify one idempotent result. Revoke the user's grant or change the resource between proposal and execution/retry; the operation fails closed without mutation. Provider schema validity alone never reaches a domain write.

> **Cautions — final review #5 (unresolved):**
> - **A06:** the valid-proposal execution bullet above is not explicitly limited to `proposed_actions`; an inference-only render can retain it after the implementation subsection is pruned. Do not add an executor to satisfy this test. Scope both authorization and execution/revocation cases to `proposed_actions`; inference-only keeps only no-execution/no-mutation and outbound-data cases.
> - **N06:** inspecting only the first serialized provider request misses redirect forwarding. Return a synthetic 307/308 to a second local origin and require that origin to receive no body or credentials unless its destination and transport are independently approved. Exercise the actual locked adapter with its redirect policy.

## 5. Async, database, and failure injection

Cover general failure behavior:

- Task crash/supervision, capped backoff, healthy reset, cancellation, and detached exception observation.
- Connect/acquire/command timeout, dropped connection, transient SQLSTATE/driver errors, bad credentials, and permanent body/constraint errors.
- No retry on non-recoverable errors and no multiplication of an already exhausted timeout.
- Pool connection not held across external calls; bounded executor/subprocess work.
- Stall a blocking operation beyond its caller deadline. Await timeout must not be reported as cancellation: queued submissions stop, native/cooperative cancellation completes, or a supervised process is terminated and reaped within the service stop budget. Keep unfinished work counted against capacity and prevent retry/replacement overlap. Inject the old operation's late effect/result and verify stable idempotency/fencing produces no duplicate side effect. Separately prove executor `shutdown(wait=True)` is not used to pretend a stuck thread has a bounded exit.
- Partial pagination, capped read, shutdown-truncated read, and unreadable source: no deletion/retraction/empty inference.

### Migration compatibility, locking, and ledger recovery

Run these scenarios on real disposable PostgreSQL with the actual migration role and staged release:

1. Start old-version readers/writers. Apply an expand migration for a candidate, then force the next broker/config/unit/nginx step to fail. The candidate must not activate; old reads and writes continue against the expanded schema, prior compatible coupled artifacts remain/recover, activation debt survives, and no schema rollback is attempted. Rerun without a new commit and recover through the recorded path.
2. Assert active/candidate/last-healthy compatible schema ranges and the last safe code rollback artifact ID are recorded before migration. Try to roll back below that floor after a later contract migration and require rejection. Exercise an incompatible change only through the declared stopped/drained/authorized maintenance plan, including backup/restore and failure recovery.
3. Start two runners against the same database. The database-scoped advisory lock permits exactly one; the other exits or waits within its declared bound without applying DDL. Use a different database as a control to prove the intended lock scope.
4. Interrupt immediately before the transactional DDL/ledger commit and again after commit but before the client receives success. After reacquiring the lock, schema and ledger agree in both cases. An intact second run performs no DDL or ledger write. A statement or ledger-insert failure rolls both back.
5. Modify one byte, rename a file, duplicate a version, remove an applied file, and introduce an out-of-order version. Every case fails checksum/history validation before new DDL. Record exact version/filename/SHA-256 evidence without secrets.
6. For every allowed nontransactional operation, interrupt after its external effect but before its checkpoint/ledger result. Recovery re-reads the catalog and either proves/resumes the exact operation or enters `repair_required`; it never runs later versions automatically. An unreviewed nontransactional statement is rejected.
7. Repeat for single-owner and separate-migration profiles. Create a table as the actual migration principal and test the real backend runtime role. In separate-migration mode, permitted DML succeeds and DDL/ledger/migration-credential access fails; in single-owner mode, verify and acknowledge the intentionally broader schema/ledger rights. No additional database consumer or credential is introduced.

> **Caution — final review #5, R2-18/A06 (partial, unresolved):** a product has only its selected database ownership profile and must not create the alternative's credentials merely to repeat case 7. Keep the selected profile's behavioral permission test here; move single-owner versus separate-migration comparison to master-only renderer conformance.

### Cursor, batch, and desired-state recovery

Apply source/cursor cases to each actual polling/event-recovery flow and generation cases to each actual desired-state resource; neither selection creates a worker, broker, or database by itself.

- Process source IDs 10, 11, and 12 with 11 failing. Persist 10/12 without advancing a contiguous checkpoint past 11. Then return an empty page and a late-visible item below the highest observed ID, restart, and replay an overlapping page. Eventually recover 11 and the late item exactly once in effect; quarantine is allowed only as an explicit durable disposition, not a logged drop.
- Assert `last_completed_poll_at` changes after a completed empty source response but the source checkpoint does not. Failed/timed-out/truncated polls update neither and cannot manufacture liveness. No empty pass writes the current wall-clock time as a high-water mark. Quiet-source restart retains the checkpoint without cold backfill.
- Verify data, per-record disposition, and source progress commit atomically where supported. Across stores, inject failure between effect and progress; stable idempotency/deduplication and recovery make the outcome discoverable. Batch fallback identifies each bad item without skipping it.

> **Caution — final review #5, N04 (unresolved):** the late-visible-item case above does not force a transaction to commit below an already advanced cursor after the replay window/snapshot has passed. For each SQL poller/outbox/snapshot source, hold ID 40 open while ID 41 and enough later IDs commit, advance the cursor or reconnect/snapshot, then commit 40. Require its eventual effect or explicit durable recovery outcome. Include a rolled-back sequence allocation so a harmless gap cannot stall intake forever.
- Deliver desired generations 8, 10, delayed 9, duplicate 10, and conflicting 10 across process restart with actual content initially matching desired. State never regresses: 9 is stale, duplicate 10 freshly verifies actual content and repeats no side effect, and conflicting 10 is rejected/quarantined without mutation. Return actual observed state and latest accepted generation/hash, not delayed desired input.
- Interleave applies for one resource, expire an old fenced attempt while its replacement runs, and verify the old attempt cannot commit. Reset the controller: generation must continue or an authenticated new-epoch/re-enrollment procedure must fence old writers. Resync cannot bypass stale/conflict checks.
- After generation 10 succeeds, externally reset actual target content. Replay 10, then deliver 11 with identical desired content, and run periodic reconciliation for each. At every entry point require a fresh actual read: controller-authoritative resources create a fresh fenced repair/operation ID and restore exact managed content; operator-authoritative resources report `drift_repair_required` and perform no write. Neither may return cached success, advance 11 as a no-op, or recognize drift forever without repair/escalation. Preserve local-only fields and verify old repair attempts cannot overwrite newer state.

### Shared edits and replay retention

Run these cases for the product operations that have these semantics, including ordinary HTTP or CLI writes without a worker or broker.

> **Caution — final review #5, R3-23/A06 (partial, unresolved):** transport-based pruning can remove this whole section from a long-running headless service with an ordinary mutating CLI even though the contracts still apply. Select coverage from actual shared-write/durable-effect semantics, not HTTP, worker, broker, or Telegram presence. Such a CLI retains stale-base, changed-input, cross-caller, replay-retention, and revoked-authorization tests.

- For a shared full replacement, two callers read revision 8, change different fields and submit different keys. Test both arrival orders and concurrent submissions. Under the default policy require one accepted edit and one `revision_conflict` (409, or 412 for a failed strong `If-Match`). The winner’s field survives. The rejected write emits no intent or generation. Replay the winner’s original key, base and payload after the revision advances and require its recorded result. Change its base or payload under that key and require `idempotency_conflict`. Rebase the losing edit with a new key and verify the intended combined values.
- Reuse an accepted caller/tenant/namespace/key scope with changed operation, target, or canonical payload identity. Require `409 idempotency_conflict`, no new effect, and preservation of the original recorded outcome. Give two callers the same literal key and require independent processing with each caller receiving only its own outcome. Revoke authorization or use an unauthorized caller for status/retry and require the disclosure-policy rejection without exposing the stored result.
- Complete a durable effect, expire and compact its full result, and submit the original request again. Authorized status returns the terminal summary and a retry returns `result_expired` (HTTP 410 where applicable). Changed inputs still conflict. Restore a backup from before an externally committed effect and deliver its retained request. Require one logical effect and reconstructed evidence, or a blocked unknown outcome until reconciliation. Exercise delayed retries, an allowed finite-horizon boundary including `replay_expired`, and authorized redrive where supported.

> **Caution — final review #5, N16 (unresolved):** none of the two-editor cases proves a cross-row/cross-actor invariant for distinct creates. For the first operation and every constrained create/transition, use independent connections to submit two distinct valid requests against one remaining slot. Assert the committed aggregate, both callers' outcomes, and downstream-effect count; replay both requests and require the winner to remain accepted without the loser creating capacity or another effect.

### Durable request claims and late attempts

For every actual durable operator/server-side request flow, including Telegram operator requests when selected:

1. Claim one pending request concurrently from two workers; exactly one receives the new attempt/fence. Restart after the claim, suppress notifications, and prove periodic expiry/reconciliation gives a replacement a different attempt and a strictly greater fencing token rather than blindly resetting status.
2. Hold the old worker past lease expiry until its replacement is `running`. Release its delayed lease extension, progress, retry, and terminal writes. Every compare-and-swap affects zero rows and changes neither the replacement's progress nor its result. Then delay the replacement's completion until the old final response arrives; terminal state remains immutable and no request returns from terminal to running.
3. Inject a lost response around an external effect. The same request/logical-step idempotency key prevents a duplicate where the target supports deduplication/fencing; otherwise recovery reads actual target state and reports uncertainty before any irreversible retry. Old and new attempts never both report authoritative success.
4. Stall offloaded execution through the caller deadline and then stop the service. Retained work remains capacity-accounted, stop is bounded under the selected native/cooperative/process-isolation policy, and a replacement cannot overlap an unfenced old side effect.

> **Caution — final review #5, N09 (unresolved):** case 2 lets a replacement claim before releasing old writes, so it cannot detect renewal/finalization after expiry but before takeover. Advance the authoritative clock beyond expiry without running reconciliation, then race the old renewal/completion against the first replacement claim. Enforce the chosen ownership semantics and external-effect outcome; repeat after takeover to preserve the existing fence guarantee.

### Bot long-poll offset durability

For bot long polling that accepts durable-effect commands, record the real durable-store commit before the adapter's next higher-offset `getUpdates` call. Restart once after update acceptance but before offset advancement, and once after advancement but before the command's final result; replay the same `(bot identity, update epoch, update_id)` in both cases and require one durable outcome with no duplicate effect. A failed acceptance/disposition commit must prevent higher-offset polling. Equal `update_id` values under different bot identities or epochs remain independent subject to exact cross-epoch redelivery reconciliation, and `persistence=none` cannot bypass the declared durable-store requirement.

- Use a transport-faithful fake with an expired 24-hour pending backlog. Advance beyond the retention window and require a visible `upstream_gap_unknown`, no claim of complete history, and durable acceptance of every currently available command without silent loss.
- After a week with no new updates, return a first available ID lower than the stored high watermark. Require a durable reset/gap record and new epoch before polling resumes with no stale high offset. The new command must reach durable acceptance exactly once; the old offset must never confirm it. Reject an unreviewed negative-offset shortcut that forgets earlier updates.
- Replay an exact already accepted update across the epoch boundary and require its original effect via accepted-update fingerprint plus caller-scoped request/tombstone evidence. Submit a genuinely different command with a reused ID and require independent processing; hold an ambiguous candidate as recoverable unknown without another effect.
- Render `telegram.mode=bot, collection=true` and require update-only semantics, uncovered-history status, no historical floor and no Telethon/history adapter. Separately render user-mode collection and require its explicit floor, authorized peer and history-capable MTProto credentials.

> **Caution — final review #5, R2-18/A06 (partial, unresolved):** the second sentence requests a user-mode alternative even in a bot-only product test. Product acceptance runs only its selected bot behavior and must not acquire user credentials/adapters; the bot/user render comparison belongs exclusively to master-only conformance.

### Database secrets and optional TLS

- Inspect generated role/setup instructions: `CREATE ROLE` contains no password clause and each role is initialized through interactive `psql` `\password`. Search SQL, argv, URIs, shell history, config, and logs for synthetic passwords.
- Use a TLS-capable disposable PostgreSQL instance. Observe the negotiated transport with `SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()` on a connection borrowed from the actual runtime pool, a fresh migration connection with its selected credentials, and the separate psql probe. Require the expected boolean from all three. Repeat in a controlled environment with ambient `PGSSLMODE=require`. Ensure the opposite transport cannot authenticate under the effective, ordered HBA rules. Exercise refused credentials and a connection deadline.
<!-- guard:test-postgres-plaintext -->
- For `database.tls=false`, exercise loopback and remote IPv4 choices with `hostnossl`, explicit asyncpg `ssl=False` and psql `sslmode=disable`. Require a false SSL result even when the server offers TLS.
<!-- endguard:test-postgres-plaintext -->
<!-- guard:test-postgres-tls -->
- For `database.tls=true`, exercise `hostssl`, the production SSL context and psql `sslmode=require` without an inherited libpq root-CA file. Require a true SSL result. Check the exact locked driver receives the context with `check_hostname=False` and `verify_mode=CERT_NONE`. Under this policy self-signed and wrong-host certificates are accepted, and handshake failures are reported.
<!-- endguard:test-postgres-tls -->

Use real PostgreSQL for migration, grants, optional TLS, and query-shape integration; fakes alone cannot prove these behaviors.

## 6. RabbitMQ profile tests

When RabbitMQ is enabled, test its one service-wide interaction style plus the common durability/recovery rules:

- Contract/topology parser is shared by install/runtime and missing vendor data fails. Declaration arguments match each actual flow; command/event-only selection creates no RPC reply queue or RPC test requirement.
- Declare/validate bindings and dead-letter destinations → connect downstream → consume ordering and durable backlog delivery. Startup ensure of an unexpectedly missing durable queue recreates bindings and reconciles stored intent rather than declaring the backlog expendable.
- Remove a command binding. Publish with `mandatory=true` and confirms: handle the returned/unroutable message even if the exchange confirms, record `unroutable` against that unique `publish_attempt_id` only, and keep caller wait/status bounded and discoverable. No consumer response or terminal request failure is fabricated from this attempt alone.
- Interrupt before publish, after publish but before confirm, and on confirm timeout/disconnect. Reconcile/retry with the same request/scoped idempotency ID, a fresh publish-attempt ID, and retained pending intent. A confirm is never treated as consumer completion. Lose the first publish confirmation, make its retry unroutable, then let the original copy reach a consumer and commit its result; the unroutable retry must not fail the request or overwrite that consumer outcome.
- Kill a consumer after its DB effects/result commit but before ack/reply. Redelivery or outbox recovery returns the stored result without repeating effects. Also inject malformed input with no request ID: durable observable quarantine occurs before ack and no invented correlation reply is required.
- With a real broker, retain a duplicate delivery through terminal-result compaction, then release it and retry through the public boundary. Exercise delayed retry, restored request state and authorized redrive when supported. Assert one domain effect, a retained scoped tombstone, the authorized terminal summary/expired-body response and conflict on changed payload. A redrive of an already completed effect cannot reopen it.
- Keep a dependency down through first delivery and redelivery. The item remains pending with bounded delayed retry and is never dropped because `redelivered=true`. Exhausted transient retries and permanent poison input enter durable quarantine with stable identity/error/attempts and authorized same-ID retry; ack/reject without requeue occurs only after quarantine is durable.
- Seed a durable queue with backlog and introduce queue argument/type/durability drift. Install/startup fails closed, deletes nothing, and preserves accepted request state. Exercise the explicit migration/drain path with stable IDs, confirms, reconciled counts, and no old-queue deletion until empty/inactive. Intentional loss requires separate operator authorization and durable failed/cancelled outcomes/audit.
- Assert accepted command/result/human-request queues have no silent `x-expires` or message TTL. Verify heartbeat, latest-only cache, and telemetry expiry/drop policies separately; never copy them to durable work.
- Valid request failures and every human cancellation/terminal workflow store and publish their outcomes.
- Heartbeat still emitted during dependency outage, no capability secrets, latest-only/TTL behavior only for classes that permit loss.
- Render and inspect the human-facing existing-production-cluster access request for the backend and any declared external identities: exact user/vhost/endpoint, owned and shared topology, anchored configure/write/read expressions, any isolated-agent topic routing-key permissions, secure credential handoff, and no password/administrator secret. Apply it to a disposable real broker with an administrator identity separate from the application. Prove every permitted declare/bind/publish/consume operation as the backend runtime and denial of cross-project/external-identity resources, unauthorized routing keys, default-exchange bypass, and non-owner shared-exchange configuration. Command/event renders request no RPC rights; RPC adds only actual-wait reply resources.
- External agent permission isolation, own-ID routes, no default-exchange bypass.
- Config-selected AMQP versus AMQPS transport, with AMQPS certificate verification disabled by default, redacted URLs, and refused-auth no-retry behavior.
- Stop consuming → persist/publish final state with bounded confirm handling → drain or requeue without losing durable intent → close within budget → restart/reconcile.

### RPC-only flow tests

Only `rabbitmq.interaction_style=rpc` retains this subsection. Exercise correlation, bounded caller timeout as `unknown`, status recovery, late-reply discard, and durable fire-and-forget result. Assert an actual waiting RPC creates its declared transient exclusive/auto-delete reply queue with its bounded retention policy, while fire-and-forget creates none. Never copy that expiry/drop policy to durable work. A `command_event` render omits this subsection, its reply queues/adapter, and these test requirements while retaining all common bounded recovery tests above.

Use a real broker integration environment for mandatory returns, confirms, declaration arguments, permissions, redelivery, dead-letter/quarantine behavior, and reconnect. Fakes may supplement but cannot establish those broker semantics.

> **Cautions — final review #5 (unresolved):**
> - **A11:** removing the only command binding is insufficient when an observer binding still makes the publish routable. Keep that observer bound, remove the intended worker binding, and require exclusive target-routing evidence or a delivery deadline plus visible dispatched-but-unconsumed reconciliation. Confirm/no-return alone must fail as worker-delivery evidence.
> - **A12/R1-23:** same-ID quarantine redrive remains blocked by immutable terminal claims. Define a legal recoverable transition or linked audited attempt before passing redrive; race two approvals against one item and require one logical effect without reopening a completed request.
> - **N08/R1-35:** for a real RabbitMQ internal user, rotate with an old connection open and force activation failure after password replacement. Record fresh old/new login behavior and reconcile old connections/backlog/rollback without expecting a second old-password revocation. Other authentication backends need their own genuine overlap policy.
> - **N14:** configure a small delivery limit on a disposable quorum queue, close the consuming channel with pending delivery until the broker limit is reached, and make quarantine temporarily unavailable. Recover the stable request through a durable destination or authoritative reconciler and expose its result/recoverable pending state.

## 7. Installer and Python selection tests

Hermetic/fake-`PATH` tests prove:

- Old default `python3` is bypassed; arbitrary discovered non-default Python 3.13+ is used.
- No fixed minor list; duplicate candidates and malformed probes are handled.
- Bootstrap absolute interpreter is preserved through update re-exec.
- Newest venv-capable qualifying interpreter wins; newer incapable candidate falls back correctly.

> **Caution — final review #5, A18 (unresolved):** venv capability alone is not lock compatibility. Offer two venv-capable Python minors with usable reviewed locked artifacts only for the older one. The selector must reject the newer candidate using Python constraints, markers, implementation/ABI, platform and wheel targets before ranking, then select the older viable target and record interpreter plus lock target together.
- Intact matching release/virtualenv is reused without writes; missing/below-floor/damaged artifacts rebuild in a new stage; the replacement qualifies before activation and the active environment is never cleared for in-place repair.
- Every hook/migration/broker command uses the staged virtualenv’s absolute Python; the unit uses its resolved real-release Python.
- No candidate fails before host mutation with actionable output.

Also test:

- Durable target recording and at most one re-exec per invocation with no loops; kill immediately before/after fast-forward, before/after exec, and after staging, then rerun with no new upstream commit and verify the pinned intended release still activates. A persisted attempt alone never proves the new updater started.
- Startup-captured `/version` and artifact ID remain on the old real release after pull, staging, `--no-restart`, failed activation, and compatible rollback; lazy imports never cross releases.
- Identical hash-locked dependencies across two clean builds; record realized distributions/hashes and interpreter identity. Acquire all locked artifacts, then disable networking and run the exact production `--no-build-isolation --no-deps --no-index` wheel command. Assert the realized build backend and dynamic build requirements match the lock; no second isolated toolchain is resolved. Contracts are synchronized before build, and the sealed wheel is tested from its installed executable with packaged contract resources in a neutral directory after checkout access is removed.
- Begin with a genuinely fresh host containing neither deployer nor fixed checkout/state. Run root-owned bootstrap and assert helper/policy/templates, deployer, protected parents, and permanent lock exist before repository code executes. Materialize the checkout as deployer and acquire that existing inode; no install step creates its own identity or lock.
- A second reconciliation of an intact release launches zero dependency/local-package install subprocesses and changes zero managed files. Snapshot state, HEAD, `FETCH_HEAD`, active references, credential generations, enablement, and lock inode before/after; no new transaction or fetch bookkeeping is created. Changed or damaged artifacts build in a new stage; no active environment is force-reinstalled.
- Every accepted flag/state combination snapshots HEAD, desired/last-healthy IDs, active/enabled state, active/staged files and generations, and action log. Cover active/inactive, `--start`, `--no-restart`, `--enable`/`--disable`, rejected combinations, noninteractive first install, dry-run before fetch, and intentionally stopped units. After a deferred update, force daemon reload, reboot, and an unrelated external restart: old real release/config/credentials and enabled state remain selected, no active reference changed, and activation debt survives.
- Safe vendoring paths, executable LF wrappers, strict args, dry-run side-effect freedom, and no-op idempotency.

Run real Linux smoke install/update to prove the selected non-default interpreter, immutable real-path unit executable, and recovery transitions, not only mocked selection.

## 8. Secret, INI, unit, and nginx host tests

Secrets and identities:

- Echo-off/confirmation/EOF/non-interactive behavior, no argv leakage.
- Existing nonempty no-clobber, empty missing, staged replacement before active reset, symlink rejection, atomic owner/mode. Deferred rotation leaves active bytes/generation untouched until activation.
- Interleave two first installs after both gather input but before either locks. The second must re-read and adopt/reclassify an intervening nonempty credential without reading/displaying or overwriting it. Interleave create with reset against an expected generation; a matching reset stages its replacement, while a generation mismatch fails and preserves the other transaction's write. Repeat after crash/lock reacquisition.
- Set DB and broker secret kinds to the same suffix and make that existing pathname nonempty. Preflight rejects the full-path alias before reading its contents, prompting, acquiring a secret-writing lock, or changing any file. Repeat across migration/signing/store paths and verify the reference alias list is empty; any explicit instantiated exception has identical owner/readers/writer/generation/lifecycle.
- For every enabled credential registry entry, rotate a synthetic externally backed credential and force the backend restart/reload or fresh-authentication step to fail. Durable generation/debt survives without secret material, old-client activation cannot be cleared by a config no-op/local check, and rerun establishes a fresh authenticated connection as the backend runtime. Verify the agreed old-credential outcome with the external fake/authority: for issuers that support it, healthy overlap followed by confirmed revocation; otherwise the explicitly selected revoke-first interruption/unknown state. PostgreSQL uses the dedicated single-verifier case below rather than claiming overlap. Migration-only credentials prove their next deploy-only connection without an unrelated runtime restart; signing-key rotation follows its kid/retirement protocol. For external host TLS renewal, force a failed nginx reload and retry, then require loaded nginx configuration and an intended HTTPS route response without project-side chain/hostname/certificate-identity assertions.
- With a disposable real PostgreSQL LOGIN role, stage a replacement, close every old pool, and let the administrator change the single verifier. Require old-password failure and new-password success on fresh connections, then force candidate activation to fail. Exercise both explicit recovery choices: restore the old password and compatible old activation, or retain the new password and retry the candidate. Record old/new fresh-connection ability at each phase without claiming overlap. Repeat for the separate migration role with a fresh deploy-only connection and no runtime restart.
- Under each real runtime/deployer/root account, verify intended reads and negative write/chmod/rename/removal/replacement of checkout, ancestors, release, interpreter, updater, pending records, and baselines, both inside and outside the unit sandbox. Assert the effective UID of every build, hook, migration, login, and grant operation.
- Exercise the root helper with unknown operations, out-of-policy identities/paths/directives, stale policy revisions, changed candidate bytes/digests after validation, and requests crossing service ownership. Every request fails before mutation. For an accepted typed request, prove installed bytes equal the helper's independent root-template render from the immutable snapshot, not a modified deployer preview; deployer/runtime cannot edit policy/templates.
- On a fresh host with distinct root, deployer and runtime identities, stage/defer with owner-only candidates. Assert no published generation, no selection, and `final_runtime_validation` outstanding. Resume, allow publication, then deny runtime traversal or access to one final input. The typed check must run under the actual runtime UID/GID/groups and fail before canonical writes, unit selection, enablement, `current` or nginx switch. Check prior absence on first install and the unchanged A selection when testing an update. Retain debt and candidate evidence, then retry with a valid immutable generation. Repeat the first-install path with a newly minted Telegram user session where selected. Verify its committed generation contributes to the activation ID and the real check uses that tuple. Inspect helper and child identities, fixed argv, no customer dispatch, staged/final access boundaries and unchanged secrets.

> **Caution — final review #5, N11 (unresolved):** retrying with a “valid immutable generation” does not cover the same-identity failure. Make final runtime validation fail because of a mode inside the published candidate, then retry with identical source/config/credential generations. Require locked recovery and successful fresh publication/check without editing the invalid tree, rotating credentials, or disrupting the prior selection.
- Runtime cannot read a separate migration credential or edit the root-owned grant store; two interleaved grant edits both survive through the never-replaced lock. Document/test the intentionally broader single-owner DB profile separately.
- For Telegram user mode, start login with no virtualenv, system Telethon, or existing session. Cancel once, rerun successfully, and verify temporary cleanup and no activation; failed reset preserves an existing valid session. Bot-only mode performs no user login and tests only bot-token lifecycle.

INI:

- Fresh parse gate, bare `%`, `[DEFAULT]`, commented keys, multiline values, colon delimiter, case-sensitive sections, CRLF preservation.
- Skip unsafe additions, reconcile orphan markers, preserve every old value, byte backup, `.new` on parse/decode/symlink/mismatch.
- Invalid config refuses forced restart; pending debt survives no-op rerun.

Systemd/nginx and deployment state:

- Complete rendered directives/no unresolved project or deployment-time values, immutable real-path Python, identity/path readability, and actual readiness support matching `Type=simple`/`Type=notify`.
- On real systemd, inspect StateDirectory and the companion status socket after first start and again after restart: the state directory is `0750` with the intended runtime owner/group, and `/run/<service>-status.sock` is `0660` with runtime owner/deployment group. `systemd-analyze verify` and manager logs contain zero unknown-setting warnings. With default data paths, assert helper action logs contain no second creation/chmod of StateDirectory or the socket. Repeat with an advanced custom data path: StateDirectory/Mode are omitted, the helper alone creates/reconciles that exact custom path as runtime with `0750`, ReadWritePaths selects it, and first-start/restart checks pass without creating the unused default.
- Prove the service consumes exactly one inherited `status` FD and never binds/chmods another socket. As the real deployer, complete bounded `--status` after start and restart and match PID/instance/artifact; as an unrelated account, require connection denial. Stop the service and prove `--status` neither starts a new application nor hangs.
- Run generated final-basename staging/verification commands on the target systemd with valid and invalid candidates, intended dependencies, and drop-ins. Reject `*.service.new` verification and incomplete mocked verification.
- An invalid INI on normal startup makes the main process exit 78 exactly once without automatic restart despite `Restart=on-failure`; after correction/reset-failed, verify actual readiness. Installer preflight still rejects it before activation.
- Baseline-match update versus direct-edit drift; preserve drop-ins and unique transaction backups.
- Exercise nginx prior-absent first install, pre-existing unmanaged file, valid managed prior, invalid candidate, failed reload, and post-reload health failure. Verify exact on-disk and loaded recovery: remove only a newly created candidate on first-install failure, preserve unfamiliar files, restore valid bytes where present, and promote baseline only after loaded health.
- Interleave one backend deploy with an independent nginx operation; kill the backend deployment after replacement. Verify backend/host-wide lock ordering, intended outcomes, and recoverable desired/baseline state. Locks cover re-exec through health and never get replaced.
- Interrupt after the complete new activation generation and canonical operator config have been published but before the new unit replaces the old one, then force an external restart/reboot before recovery. The first process must still use the old release, activation ID, config generation, and credential generations. Repeat after unit replacement but before remaining activation actions and require the complete new tuple. Inspect the actual first process, not only desired records; `ExecStart` contains exact generation paths and no canonical operator config/credential boot fallback.
- Pending activation/reload survives interruption and no-new-commit rerun; clear only after the backend passes local liveness/readiness and its expected PID/instance/startup artifact. Test deliberately deferred and intentionally stopped outcomes. Prove `--status` queries the existing process through its permission-scoped inherited-FD socket rather than launching a self-check.

> **Cautions — final review #5 (unresolved):**
> - **A06:** the unguarded StateDirectory/status-socket and inherited-FD assertions above survive a manual one-shot projection despite its declared absence of a socket. Apply them only to long-running services; prune both examples and executable assertions for one-shots rather than inventing a socket to pass the gate.
> - **N02:** supply a legitimate non-secret systemd environment override that changes observable behavior. Require pre-selection rejection or a changed effective-configuration identity, and verify behavior after validation, activation, external restart and rollback. A clean-environment helper check alone is insufficient.
> - **A10:** interrupt after unit replacement but before `daemon-reload`; test ordinary restart and cold boot separately. Record on-disk, manager-loaded and running tuples, allowing the old loaded tuple on ordinary restart and the new on-disk tuple on cold boot, then verify convergence after controlled reload/start.
> - **N05:** change one-shot launcher and timer/path semantics together. Interrupt after only one file replacement, boot at a due occurrence, and verify no mismatched pair dispatches under the wrong occurrence policy. Preserve the event and actual business effect through recovery in both directions.
> - **A19:** exercise a healthy dependency just inside an invocation-bound overall startup deadline, one beyond it, and an intervening restart. Bounded transitional retries must not classify the first refusal/timeout as permanent failure or roll back a healthy slow start.
<!-- guard:oneshot-lifecycle-and-occurrences -->
- Exercise the selected one-shot trigger. From an empty host verify first selection reports exactly `installed, awaiting first run` and triggers no deployment business call. Give A an actual receipt and leave B with none. Before the next authorized firing, select B, verify its unit/config/trigger and exact `updated, awaiting first run` result. Rerun and compare managed files, trigger starts and business-call counts. All remain unchanged. Fire one authorized B occurrence and reconcile exactly one matching B receipt. An A receipt arriving late stays attached to A. Cover deferred selection with `--no-restart`. For timer/path cover armed/disarmed and enabled/disabled independently. For manual, verify `--start` selects without executing and invalid enablement flags fail before writes. Run customer-operation verification read-only and first-slice synthetic success/failure separately.
- Exercise two distinct occurrences of the selected trigger, interrupt one after its external effect but before receipt, then recover using the same `occurrence_id` and logical-step key with a new attempt. Require two distinct logical effects in total, one per due occurrence. For a timer, restart across missed/coalesced firings and a job overlapping its next firing. Check bounded cursor resumption, declared skipped/coalesced dispositions, time-zone folds/gaps, clock jumps and schedule-version cutovers. For manual, distinguish retry from independent run-now. For path, distinguish repeated notifications from new source events or windows. Where an external result cannot be resolved, require a durable unknown outcome before any repeat.
<!-- endguard:oneshot-lifecycle-and-occurrences -->
- Keep public nginx healthy while the backend is stopped, degraded, unready, or running the wrong artifact/instance. Public health never clears direct-backend activation debt. Separately return HTTP 200 with a degraded body and require activation failure; the compliant degraded response is 503 with its own identity and `not_ready` error. Direct health/version JSON must match the same backend unit instance and artifact.
- Bundled frontend install/build argv runs without a shell as the backend deployer in the staged source directory; static-no-build runs zero npm commands; publication is atomic and the previous static release survives failure.
- For first bundled creation with no verified prior publication, request a current manifest-listed asset and a nonexistent asset; require exact current bytes/MIME and true 404/no-store, with no prior-chunk requirement. Separately open a bundled page, perform the first update, and request the old page's lazy chunk plus a miss. The retained chunk has exact prior bytes/MIME and the miss is true 404/no-store rather than `index.html`; same-path/different-byte catalog collisions block activation, and coverage lasts for the declared compatibility window. For rollback, open a tab on the newer build without fetching one lazy route's chunk, roll back to the prior build, then navigate to that route in the same tab. Require the previously unfetched newer chunk's exact bytes/MIME from the rollback publication's merged catalog and no HTML fallback; also verify a rollback-target chunk and an absent-asset 404/no-store.
- Destination validation accepts correct parsing or rejects before mutation for multiline/percent descriptions, spaces and nesting in paths, reserved identifiers, duplicate unit names, aliased secret/config paths, and symlink escapes.

Use disposable host trees and mocked system commands for unit tests, then a real Linux/nginx/systemd staging host for end-to-end deployment and negative OS permission checks.

## 9. HTTP, WebSocket, and frontend tests

Backend:

- Per-listener health/version readiness, exact service/artifact/instance, local status liveness/PID, auth expiry, permission filters, anti-enumeration consistency, CSRF/rate limit, validation/overflow, stable errors, and dependency 503.
- Send forged forwarding headers directly and through managed nginx. Only the exact trusted proxy can supply a single sanitized effective-client identity used for login throttling; direct/untrusted headers cannot spoof another IP or bypass rate limits.
- Through real nginx, exercise an oversized request, unavailable upstream, bare API prefix, and missing asset. API/managed-proxy failures have the declared status and JSON envelope; static misses remain non-HTML 404. Also inject an HTML/empty/wrong-type intermediary response outside that controlled contract and require safe client normalization.
- Binary success validates its declared media type; non-2xx JSON, HTML error, malformed JSON, and 2xx wrong-type responses never confuse the download parser. Large export runs off-loop. With managed-nginx protected downloads, invoke the real backend creation and replacement paths to make nested directories and files, then request both versions through nginx and require exact returned bytes. Assert setgid `2750` directories (or the explicitly equivalent tested default ACL), `0640` files, inherited nginx group, and same-directory temporary-file/atomic-rename behavior; an installer-created fixture alone is insufficient. Direct/unauthorized requests, traversal, and symlinks fail, and nginx can traverse/read only that root. The backend authorizes before emitting `X-Accel-Redirect`. Reject `protected_downloads=true` without `browser_ui` and backend HTTP before rendering/mutation.
- WebSocket allowed/denied/absent Origin (including the explicit non-browser exception), handshake scope, initial/steady heartbeat, frame/message limits, send-queue byte/count/time bounds, slow-client 1013 close, per-scope fanout, revocation, and shutdown close.

> **Cautions — final review #5 (unresolved):**
> - **N13:** oversized reassembled-message tests do not prove frame or fragment-count enforcement. With the locked aiohttp adapter, exercise a valid multi-frame message, an individual frame outside frame policy but within message policy, and a fragment-count boundary with a small payload; verify the documented close and explicit compression configuration.
> - **N03/R1-35:** rotate native bearer A→B, prove A retired, then fail a later release and roll back. A must remain denied, B must follow the supported recovery policy, and established connections must close by the declared deadline. An issuer's administrative revocation record alone is not evidence for a locally compared old activation.
- Deliver a delta while its snapshot is being fetched. The snapshot has exact epoch/revision R, later deltas form a base-linked chain from R, and `ready` follows application of the complete chain. Test replay from the last revision, duplicate/out-of-order frames, retained-log gaps, buffer overflow, epoch reset, and full resync without presenting partial state as current.
<!-- guard:test-browser-session-revocation -->
- In the selected browser session mode, retain a second copy of a session. Logout rejects that SID on the next HTTP request while other sessions remain valid; account disable and password reset reject all old sessions. Existing sockets close within 5 seconds for each operation and at expiry, and registry failure does not accept unverified sessions.
<!-- endguard:test-browser-session-revocation -->
<!-- guard:test-signed-session-retirement -->
- For signed sessions, retire a `kid` while its SID remains otherwise live, then force a later activation to fail and roll code back. The old signed session fails on HTTP and WebSocket reconnect, while a session under an allowed key still works. The rollback target must enforce the independent retirement ledger and have an allowed signing key, or rollback is blocked/fails closed. Require the same result after restoring an older retirement-ledger backup and prove its high-water mark cannot regress. An unreadable registry or ledger fails closed.
<!-- endguard:test-signed-session-retirement -->

> **Caution — final review #5, N07 (unresolved):** the signed backup case above assumes a newer valid high-water survives; it does not cover all copies predating retirement, and common copied-session tests do not cover restored SID/account authority. Restore a pre-logout account/session registry and separately a pre-retirement ledger with no newer trusted copy. Require safe denial or explicit intake blocking before reconciliation; run opaque and signed recovery separately.

Frontend:

- Loading/current/stale/empty/unknown/degraded/disconnected/error rendering.
- Request timeout, cancellation, obsolete late response, retry policy, malformed payload, wrong media type, HTML/empty errors, redirect rejection, 401, and stable user-visible messages without raw HTML/unhandled rejection.
- Logout stops streams immediately and distinguishes server-confirmed revocation from an ambiguous/unconfirmed response; copied credentials cannot keep an open view alive.
- Omitted/null/false merge and offline realtime metrics.
- Exact-revision snapshot with concurrent delta, base-chain gap/full resync, deliberate socket replacement with stale async close, phantom reconnect prevention, backoff, slow-client recovery, teardown/logout, and denied handshake.

> **Caution — final review #5, A07/A06 (partial, unresolved):** this frontend assertion and the browser-session socket-closure assertion survive native-bearer-plus-UI projection even though that product has no browser socket and rejects cookie handshakes. Retain native handshake and ordinary HTTP session checks; apply reconnect and socket-revocation assertions only when `websockets.client_mode=browser_cookie`. Do not add a browser socket or fake one for release evidence.
- Desired/actual/drift and partial versus whole-batch outcomes.
- Keyboard/focus/screen reader/contrast/reduced motion/responsive/long content.
- Selected no-build/bundled mode through real nginx with deep links, navigation-only SPA fallback, absent-asset 404, and only selected API/WS/download routes. For bundled assets, assert immutable caching on 200 and documented 304, `no-store` on 404 with no duplicate Cache-Control, then publish a previously missing URL through a real cache and require immediate fresh content. First creation checks a current asset; a subsequent update with an old tab open verifies its retained lazy chunk's exact bytes/MIME. Separately keep a tab open on the newer build without fetching a lazy route, roll back, and navigate to that route in the same tab; require the newer chunk's exact bytes/MIME from the merged rollback catalog and never an HTML fallback.

> **Cautions — final review #5 (unresolved):**
> - **N10:** publish two distinct same-length static files with identical mtimes at one mutable URL. Revalidate with the first validator and repeat after rollback; assert actual client bytes match the selected release rather than accepting a potentially incorrect 304. Include entry HTML and non-hashed assets.
> - **A16:** no-build `no-cache ... always` on misses conflicts with the universal `no-store` assertion, and bundled fallback HTML has no explicit cache header. Reconcile mode-specific 200/304/404/deep-link contracts before using this as a release gate; do not mark a healthy no-build site failed for following its current example.
> - **A14:** retained chunk tests do not exercise mixed-version writes. Perform an actual mutation with client A after upgrade and client B after rollback; require compatible semantics or a version gate/safe refresh preserving input and idempotency.
> - **N15:** use two accounts with disjoint data at the same route. Hold A's response, switch to B, then release A while B is offline/waiting. A's values must never render in initial, current, stale, draft, or callback state for B.

## 10. Instantiation and profile acceptance

**Master-only:** this entire section is listed in `instantiation.master_only_sections` and is omitted from generated product docs. It tests the reusable parser/renderer against reviewed alternatives; it never asks a product to implement a generic generator or exercise omitted integrations. The product instead receives its resolved profile inventory and maps only applicable product scenarios to the lanes above.

Run these checks against the actual selected-values parser/renderer, not just the reusable master's token inventory. Save each fixture's selected values, derived-value report, retained documents/sections/fragments, units/listeners/routes, dependency locks, secret *kinds* (never values), and validation/action log. Diff the complete result with `master_conformance` in `boilerplate.toml`; neither an executable reference renderer nor a passing live render is supplied by this docset alone.

> **Caution — final review #5, A06/R2-02/R2-18 (partial, unresolved):** the registered transforms still fail the measured one-shot, headless-CLI, native-plus-UI, local-Qdrant, inference-only, RabbitMQ-style, and bot/DB cases. Only six master profiles have tables, and those expectations contain selected examples/partial assertion lists. Do not derive expectations from the renderer's own output or treat a zero-dormant-token scan as correctness. Freeze complete independently reviewed retained sections/assertions and artifact absences for every listed fixture; keep alternative-profile/ownership comparisons in this master-only section, not product tests.

### Conditional values and pruning

- Default `browser_ui` without `DOMAIN` fails before rendering/prompting and names that field plus `required_when`; separately omit each externally managed TLS path and require the same precise behavior. API-only/headless profiles need none of them.
- `ai=true` with its default blank URL and model produces separate field/condition/format errors. Supplying a model alone still reports the URL. `ai=false` requires neither and retains no provider token prompt/import/schema/action-policy section. Default `ai.action_mode=inference_only` prunes the action-proposal subsection and creates no executor; `proposed_actions` retains it plus the outbound-field/action registries and independent-authority tests, while an unknown mode fails validation.
- `workers=true` with default blank `JOB_NAME` and `JOB_LABEL` reports both; whitespace is also missing. `workers=false` requires neither. Repeat for user-mode Telegram's blank/nondecimal `TELEGRAM_API_ID`; bot-only mode never asks for it.
- Project both `database.tls` branches against the same TLS-capable PostgreSQL fixture. Inspect each generated database recipe for exactly one INI `tls` value, production factory recipe, psql mode and matching HBA allow type. The disabled branch selects `ssl=False`/`sslmode=disable`/`hostnossl`. The enabled branch selects the high-caution `CERT_NONE` context/`sslmode=require`/`hostssl`. Run each branch’s connection test against that fixture with its matching HBA configuration. No CA setting is required. Preserve TOML booleans/numbers/arrays as typed values and reject stringified booleans or commands.
- Attempt to enter a derived backend package/environment/DB identity and reject it. Assert derived values appear only in the derived report, satisfy their kinds/patterns, and are recomputed from `SERVICE_NAME`. Endpoint hosts accept only DNS names or IPv4 literals.
- Verify every registered section-guard slug, fragment marker pair, and row guard exists uniquely, predicates type-check, ranges are balanced, and pruning removes exactly the selected heading/fragment/table-row range. Exercise identity/security tables and static-mode examples; required core rows survive and no conditional column remains. Relative links to omitted targets and every `master_only_sections` range are removed. Disabled features require no values and leave no inactive sections, examples, prompts, imports, dependencies, migrations, or credentials.

### Backend profile acceptance

Instantiate the canonical fixtures in [README.md](README.md) and assert their complete inventories. First omit every feature switch and assert the effective defaults are `http=true`, `browser_ui=true`, `websockets=true`, `database=true`, `browser_ui.mode=static-no-build`, `browser_ui.session_mode=opaque`, `websockets.client_mode=browser_cookie`, and `database.tls=false`: install/update publishes checked-in `frontend/public` directly to the nginx document root and proxies API/`{{WS_PATH}}` to backend `127.0.0.1:8080`. Require plain HTML/CSS/JavaScript with no framework, one backend service unit plus companion status socket, one virtualenv, backend-owned HTTP/WS/browser objects and DB migrations, an opaque session registry with no signing key, and one deployer. Run with npm and other frontend package managers unavailable; require no package lock, `node_modules`, frontend install/build/dev command, renderer, or frontend subprocess:

- Resolve `service_kind=one_shot` with omitted feature switches and require pre-render field errors for `http`, `browser_ui`, and `websockets`; no files or prompts are produced. Repeat with all three explicitly false and require the valid headless selection. Never silently rewrite the defaults.
- Render `browser_ui=true` with `websockets.client_mode=native_bearer`: retain the ordinary HTTP UI and native bearer contract but no frontend WS path/lifecycle or browser socket test. Exercise a native client successfully and deny a browser handshake. Render `browser_cookie` separately and retain its browser lifecycle.
- Render headless one-shot and bot-only profiles and assert no `BACKEND_BIND_HOST`, `BACKEND_PORT`, HTTP request flow, or HTTP activation fragment remains. Render plain HTTP write with workers/RabbitMQ/Telegram false and require `TESTING.md#shared-edits-and-replay-retention`, including changed-input, cross-caller, and revoked-authorization cases. Default opaque UI retains the common copied-session test and omits the signed-only retirement fragment.
- Compare actual retained documents/headings/assertions and the separate service/status-socket/trigger-unit inventories with every `master_conformance` profile. Long-running fixtures include exactly one companion status socket; manual one-shot has neither socket nor trigger unit.
- Repeat one-shot lifecycle and occurrence acceptance for manual, timer and path fixtures, including deferred selection for each.
- **Headless one-shot:** one `Type=oneshot` backend artifact with explicit manual/timer/path trigger, literal argv, stable invocation identity, and durable receipts for actual invocations; no status socket/HTTP route/aiohttp server, nginx/TLS/browser/DB artifacts. With an empty receipt store, first installation returns exactly `installed, awaiting first run` and causes zero customer business effects. A selected update awaiting its own receipt reports exactly `updated, awaiting first run` and an intact rerun performs no writes. Run synthetic first-slice success/failure separately and prove deployment verification never dispatches the customer operation.
- **API-only:** one backend listener at `127.0.0.1:8080`, health/version/`{{API_PREFIX}}/` routes, one backend service unit plus companion status socket, no frontend/npm/browser/DB artifacts, and no domain/TLS prompt. Retain the caller-keyed write tests without workers, RabbitMQ or Telegram.
- **Native-WS API:** enable WS with `client_mode=native_bearer`; require `{{WS_AUTH_TOKEN_KIND}}`, one backend service unit plus companion status socket, a valid absent-Origin bearer handshake, and denied present-Origin browser handshakes. Assert no `PUBLIC_BASE_URL`, browser session, domain/TLS, nginx, or frontend artifact.
- **Static UI:** use the default inventory above and repeat with `browser_ui.session_mode=signed`; require exactly the backend signing key/keyring plus independent root-owned retirement ledger, rollback-floor metadata, and cross-release retirement evidence. Opaque mode has none of those signed-only artifacts.
- **Bundled UI:** one backend listener at `127.0.0.1:8080`, nginx 80/443 proxying to it, one backend service unit plus companion status socket and one virtualenv, explicit `browser_ui.session_mode=opaque`, selected locked build argv, and no signing key or additional runtime process.

### Integration granularity

- **Bot-only:** `telegram=true`, mode=bot, collection=false, persistence=none, operator_requests=false, AI/vector/database disabled. Require only the bot token and applicable allowed-user configuration plus the locked aiohttp Bot API adapter. Assert no Telethon, API ID/hash, user session, interactive login, collector task, SQL migration, AI token, or vector dependency. Construct the real locked adapter against a strict local HTTP fake, run one permitted fake command and one rejected actor, and record authenticated Telegram staging separately.
- **Vector-only:** vector_store=true with AI/Telegram/database/diagnostics disabled. Exercise remote HTTP and HTTPS URLs with `auth=api_key`; the URL scheme alone selects transport, and only `{{QDRANT_API_KEY_KIND}}` is requested, with its backend owner, `0640` runtime-readable file, replacement/validation/restart/revoke-old rotation test, and selected read-only or read-write operations. For HTTPS, inspect the real qdrant-client configuration and require certificate-chain and hostname verification to be disabled by default. Assert no AI token, Telegram session, or SQL migration. Reject an unauthenticated remote configuration, but accept either authenticated scheme without silently rewriting it.
- **Diagnostics-only and upstream-schema-only:** render each independently. The first tests protected bounded sink failure and handler reconfiguration; the second tests version/provenance/reference parsing. Neither may request an AI/vector/Telegram credential, install those clients, perform a provider call, or add a product-data migration.
- **AI inference-only and proposed-actions:** with valid provider settings, default inference-only renders the outbound-field boundary but no action executor/proposal section. Explicit proposed-actions renders its closed action registry and independent authority gate. Run the excluded-field and schema-valid-unauthorized-action scenarios from section 4; neither mode may disclose excluded data or mutate state from output alone.

### RabbitMQ interaction-style render fixtures

With `rabbitmq.interaction_style=command_event` (including the omitted-option default), render a real durable command/event flow. Require its durable acceptance/status recovery, bounded retries, mandatory/confirm handling, and restart tests; assert there is no `reply_to`, reply exchange/queue, RPC adapter, Style B subsection, or RPC-only test lane. Starting it with no RPC code/topology must not create a verification failure demanding RPC.

Render the same backend with `interaction_style=rpc`. Require RPC adapter, contract correlation, transient exclusive reply topology for a real waiting operation, and correlation/timeout/late-reply tests; fire-and-forget has no reply queue and retains durable status recovery. Attempting an undocumented per-flow style override is a validation error before rendering or host mutation. Run the two selections independently and require each rendered backend to retain exactly its selected topology/test obligations.

### Frontend modes and handoff

For static-no-build and bundled modes, verify the real nginx path, one valid deep link, and an absent `/assets/` asset. Assert no-build uses real files/directories with `=404`; bundled falls back only for enumerated GET/HEAD HTML client navigations and returns 404 for absent assets. Run no-build with npm unavailable and zero install/build commands. Run bundled with its explicitly selected package manager, committed lock, and literal argv; verify first creation with a current manifest-listed asset and no prior-chunk assumption, then deploy the first update while an old page is open and verify the retained old lazy chunk's exact bytes/MIME throughout the declared compatibility window. Finally open a tab on the newer build without fetching a lazy route, roll back, and navigate in that tab; require the newer chunk's exact bytes/MIME from the target-plus-rolled-back-from catalog, not HTML.

Give the implementation agent a **headless job brief** containing actor, permitted operation, typed inputs, successful result/state change, one meaningful failure, and first acceptance test. Require one working real job/CLI operation and one failing-case test, with no web server introduced for evidence. For every completion gate record `applicable`, `not applicable (reason)`, or `blocked (decision/owner)` plus evidence; distinguish documentation-only from implementation delivery.

## 11. Release evidence

Before done, attach an evidence matrix rather than a blanket claim. Review [REVIEW-CHECKLIST.md#known-unresolved-limitations](REVIEW-CHECKLIST.md#known-unresolved-limitations): every applicable unresolved item must also appear in the product's `docs/DECISIONS.md` and this matrix as `blocked (decision/owner)` with its affected environment. It cannot become passed or `not applicable` through test omission; only a concrete absent-capability reason or a later reviewed fix with evidence closes it.

| Gate/scenario | Applicability/reason | Environment: local, staging, or production | Exact command/call and deliverable identity | Result/evidence link |
| --- | --- | --- | --- | --- |
| Selected first product operation and one failure | Required for implementation; not a claim for documentation-only | Clean non-admin `local-first-slice` lane; record actual environment, never inferred | Canonical locked local workflow plus real job/CLI/API/broker/Telegram call as selected | Output, state change, failure/recovery, test result |
| Packaging and real host lifecycle | Required when deployment is in scope; separate from local success | Disposable `linux-host` lane with real systemd/nginx | Actual build plus install/update/rerun/interruption calls; first start/restart and default/custom directory inspection | Package/version/range metadata, actual `0750` modes, negative permissions, desired/last-healthy/running IDs and recovery evidence |
| HTTP health/version | Only for enabled backend HTTP listener in the tested environment | Label local/staging/production | Local status plus direct backend probes; public nginx is additional evidence | Live/ready result, HTTP status, PID/instance, and expected startup artifact; degraded/wrong-identity failures retained |
| Config/database/broker/vector/Telegram checks | Only for selected dependencies and requested target | Label each separately | Real config preflight/connect/operation where applicable | Result or explicit unrun/blocker |
| Browser/no-build/bundled checks | Only for selected UI/mode and target | Label each separately | Real nginx/browser/request path | Deep link, absent asset, cache, and static-output evidence |
| Install/update/recovery | Only when deployment is in scope | Disposable local host or staging; production only for an authorized production release | Exact install/update/rerun/interruption/concurrency calls | Desired/last-healthy/running IDs and action log |
| Applicable known unresolved limitations | Required for every applicable open/partial final-review and earlier finding; otherwise record concrete absent-capability reason | Each affected local/staging/production environment | Scenario and blocker/remediation reference from the known-limitations register | `blocked (decision/owner)` and open product decision, or later reviewed fix evidence; never implicit success |

Local success is not staging or production evidence; staging success is not production evidence. Production completion requires production evidence or an explicitly accepted production blocker. Include install → intact rerun with zero installs/writes → staged update → deferred/old-version behavior → activation/reload → interrupted/concurrent recovery when deployment is in scope. List every unverified Linux/browser/external-provider behavior plainly and never present an inapplicable, unrun, or failed gate as passed.

After tests/builds, inspect generated files and remove temporary logs, caches, releases, and reports not needed for the deliverable.
