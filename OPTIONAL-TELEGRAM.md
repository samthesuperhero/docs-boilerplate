# Optional Telegram profile

> Enable only when `telegram=true` in `boilerplate.toml`. Select exactly one `telegram.mode`: `bot` or `user`. Bot mode uses a hash-locked aiohttp HTTP Bot API adapter and only an externally issued bot token. User mode uses MTProto through Telethon 1.x on Python 3.13+: declare `telethon>=1,<2` only in the user-mode optional dependency group and resolve one reviewed/tested 1.x release with its complete transitive set and hashes in `requirements.lock`/`requirements-dev.lock`. Package metadata, exact lock, and deployed distribution are separate checks; a prose “1.x” comment is not a compatibility constraint. Neither transport inherits the other's dependencies or credentials. The backend core does not require Telegram packages when Telegram is disabled; bot mode does not imply Telethon, user API/session settings, interactive login, collection, storage migrations, or operator requests.

## 1. Choose the Telegram identity

Telegram's HTTP Bot API and MTProto user API are different contracts; do not conflate them:

<!-- guard:telegram-bot-identity -->
- **`telegram.mode=bot`:** constructs the production aiohttp adapter for the HTTPS Bot API base endpoint, authenticates requests with the externally issued `{{TELEGRAM_BOT_TOKEN_KIND}}` secret, and uses only Telegram's bot capabilities. The token is sent through the adapter's reviewed request authentication mechanism, never logged or placed in argv. Restrict privileged commands to explicitly configured numeric Telegram user IDs and validate chat/user on every command. No Telethon distribution, API ID, API hash, user session, or phone/code login is requested, installed, or retained.
<!-- endguard:telegram-bot-identity -->
<!-- guard:telegram-user-identity -->
- **`telegram.mode=user`:** a real user account over MTProto uses Telethon with application `api_id`, API hash, and a user session. This is the application API, not Bot API token authentication. The session grants account access and is a high-value credential.
<!-- endguard:telegram-user-identity -->

<!-- guard:telegram-user-settings -->
User-mode-only settings:

- Nonempty decimal non-secret API ID: `{{TELEGRAM_API_ID}}`
- API hash secret kind: `{{TELEGRAM_API_HASH_KIND}}`
- User session secret kind: `{{TELEGRAM_SESSION_KIND}}`
<!-- endguard:telegram-user-settings -->

The selected bot token or user API hash/session has a deployer-owned, backend-group-readable `0640` canonical operator record under {{CONFIG_DIR}} as specified in [SECURITY.md](SECURITY.md); the running backend reads only its root-owned immutable activation copy. Never place any of them in INI, source, logs, argv, or frontend. Validate all mode-conditional values before rendering; disabled modes require none of their values and retain none of their prompts/files.

Import the selected adapter lazily. Telethon is imported only inside user-mode MTProto and login paths and is absent from bot-only dependency metadata and locks; the bot-only adapter uses its locked aiohttp client. Shared runtime, tests, descriptors, scripts that do not need Telegram, and backend import-light modules import without either integration.

## 2. Interactive user-session minting

This section applies only when `telegram.mode=user`; it is absent from a bot-only render. A user session does not exist until a human completes phone → one-time code → optional second-factor login. Installation follows this order: collect all external inputs and explicit login consent; create the protected identities/directories; stage the release and virtualenv with Telethon; stage the non-secret config and API hash generation; then invoke the login helper and commit its session only to the staged generation. A clean host therefore never needs a pre-existing virtualenv, system Telethon, or session.

The helper runs as `{{APP_DEPLOY_OS_USER}}`, not root or `{{APP_OS_USER}}`, through the staged release’s absolute `.venv/bin/python`:

- Prompts and diagnostics go to stderr; the serialized session is emitted only through a controlled stdout marker captured by the deployer-owned provisioner.
- Do not print the session into terminal scrollback or logs. The helper inherits no unrelated root credentials or migration secret.
- Reject blank codes and confirm authorization before serializing. A nonempty but unauthorized string is not a valid session.
- Commit only the validated session through the common atomic no-follow writer with final owner `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` and mode `0640`. Never create an empty session placeholder.
- Existing valid sessions are not re-minted. Reset collects consent, prepares the environment, obtains and validates the replacement before discarding the stored session; cancellation or terminal-less reset fails with the old value intact and no empty replacement.
- Cancellation or failed login removes only the transaction’s temporary login/child artifacts and unauthorized session data. On first install, retain the already validated staged environment and non-session config for an idempotent retry, but do not activate the service; report the missing session and exact rerun command. A retry reuses intact artifacts without forcing package installation.
- The validated staged session generation is an input to the final activation ID. Freeze it before deriving that ID and rendering literal boot paths. The deployer checks protected staged content. At activation the helper publishes the complete unselected generation and checks its final paths as the runtime identity before any unit can select it.
- Failed login gives actionable credential/code/rate-limit errors and never reports successful provisioning. `--non-interactive` first install with no valid existing session fails before host mutation; update with a valid existing session remains noninteractive.

The same adapter builds the client for login, runtime, and explicitly allowed operator tools so credential/session handling cannot drift.

## 3. Connection ownership

A Telegram user session may permit only one live connection in the deployment profile; duplicate authorization keys can disconnect/log out peers. Therefore:

- Run one shared Telethon client in one owning process/event loop unless Telegram behavior and session type explicitly allow otherwise.
- Multiple supervised jobs share that client and the same loop; isolate their failures and respect shared rate/flood budgets.
- Do not run a second standalone user-session tool while the service is connected. Use a durable request to the owning service or stop the service under an explicit operator procedure.
- Browser UI contains no Python Telegram adapter or user session. It consumes only authorized backend API data or a versioned external contract.
- On shutdown, stop jobs and disconnect Telegram even if DB/other cleanup fails or times out. Bound every step within the unit stop budget.

Bot mode has no MTProto session. Its HTTP Bot API adapter still has one explicit owner, bounded requests/long polling, flood/rate handling, reconnect, and shutdown behavior; close its aiohttp session within the unit stop budget.

<!-- guard:telegram-bot-update-gaps -->
For bot long polling that accepts commands with durable effects, receiving a `getUpdates` response or scheduling a handler is not acknowledgement. Before any subsequent `getUpdates` request uses an offset greater than such an update's `update_id`, durably commit either its accepted-update record with a recoverable pending disposition or its completed/quarantined disposition in the flow's declared owned store. If that commit fails, leave the offset unadvanced. Restart reconciliation handles both a crash before offset advancement and a crash after advancement; neither may lose or repeat a durable effect. `telegram.persistence=none` does not waive this rule: such command flows must name their owned durable store, without silently adding SQL, or must not claim durable effects.

Persist per bot identity the last successful poll time, last update receive time, highest accepted ID, upstream sequence epoch, accepted-update records/fingerprints and caller-scoped request/effect tombstones. Deduplicate within an epoch by `(bot identity, update epoch, update_id)` and bind the accepted command to its caller-scoped request/idempotency identity so replay returns the recorded outcome without another effect.

Telegram retains incoming bot updates for at most 24 hours. Define poll/outage alerts with a safety margin before that boundary. After an outage or uncovered interval, record `upstream_gap_unknown` with the last confirmed time/ID and first newly available time/ID; do not report a complete history or infer that no updates occurred. Bot API cannot recover an expired pending backlog.

Update IDs are sequential only within an upstream sequence: after at least a week with no new updates, Telegram may choose the next ID randomly. Before a higher-offset poll after such update silence, or on a transport-faithful reset signal, persist a reset/gap record, open a new update epoch and omit the stale offset to retrieve the earliest currently unconfirmed updates. Never send the old high offset that would confirm a newly available lower ID. Do not use a negative offset, which forgets earlier pending updates, except through a separately reviewed and authorized discard decision with visible outcomes. If a lower ID arrives unexpectedly before reset reconciliation, accept no higher-offset confirmation until the gap/epoch state is durable.

Across epochs, reconcile an exact redelivery through retained accepted-update fingerprints and the command's scoped request/effect tombstone. A different command with a reused ID must not be suppressed; an ambiguous candidate remains recoverable/unknown without a new effect. Apply the durable replay-retention contract in [CONTRACTS.md](CONTRACTS.md) to these identities. Report uncovered intervals and duplicate/reset reconciliation in operator/product status.
<!-- endguard:telegram-bot-update-gaps -->

## 4. Bot and human-in-the-loop interactions

For privileged bot control:

- Allow only configured numeric Telegram user IDs; usernames/display names are not authorization.
- Keep command parsing explicit and scoped. Preserve raw identifiers verbatim and handle unexpected message shapes safely.
- Localize user-facing prose separately from stable commands/IDs. Avoid markup parse modes when untrusted content could break formatting unless escaping is rigorous.
- Pending in-memory correlations are ephemeral unless persisted; restart behavior and request retry are documented.

With RabbitMQ, a solver flow may use:

1. `solution_required` event with durable `request_id`, kind, and non-secret context;
2. a correlated answer command on the requester’s command plane;
3. `solution_cancelled` on logout, supersession, give-up, and shutdown;
4. a distinct terminal failure event when no human request remains pending.

Do not broadcast live capability/challenge URLs or OTPs to unknown subscribers. If a challenge image must be shown, fetch and transmit it under the reviewed contract rather than publishing a credential-bearing link. Connect the messenger before consuming durable solver backlog; ack only successful handling.

## 5. Collection architecture

This section applies only when `telegram.collection=true`. Choose polling, event-driven handling, or both per source. Bot-only command handling with `collection=false` retains none of these collector tasks, cursors, descriptors, or storage requirements. Bot collection promises only currently available Bot API updates; arbitrary historical backfill is exclusive to a history-capable user/MTProto identity with authorized peer access.

Choose `telegram.persistence=none` only for explicitly volatile/in-memory progress or another documented non-SQL store. Select `telegram.persistence=database` plus `database=true` when SQL-backed snapshots/history/cursors are required; only then add the Telegram owner's SQL migrations. Browser UI selection never adds Telegram storage or migrations.

### Polling

- Own three separate per-source values: the Telegram/source checkpoint, durable per-record processing dispositions, and `last_completed_poll_at` for source liveness. Do not use a wall-clock poll time or an empty response as a source checkpoint.
<!-- guard:telegram-bot-update-only-collection -->
- For `telegram.mode=bot`, collection is update-only. On an empty checkpoint begin with currently available Bot API updates, not an arbitrary historical floor. Preserve their available order and deduplicate by bot/epoch/update identity. Explicitly report that older chat history and expired pending updates are unavailable; never invoke or imply Telethon/`messages.getHistory` in this mode.
<!-- endguard:telegram-bot-update-only-collection -->
<!-- guard:telegram-user-history-backfill -->
- For `telegram.mode=user`, an empty checkpoint may start a bounded/resumable backfill from an explicit floor only through a history-capable MTProto identity with suitable credentials and an authorized accessible peer. Afterwards read incrementally in the documented deterministic order with a unique message ID tiebreaker. Retain replay overlap or an inclusive lower bound and deduplicate by stable source/chat/message identity. Report any interval the upstream history cannot cover.
<!-- endguard:telegram-user-history-backfill -->
- For each fetched item, durably record `pending`, `applied`, `retry_scheduled`, or `quarantined` with the item identity and attempt/error metadata. Commit stored item data, disposition, and source progress atomically when SQL persistence is selected. Advance a contiguous high-water checkpoint only past durably applied or explicitly quarantined items; a failed item must remain retryable or quarantined, never logged and silently skipped.
- `last_completed_poll_at` records a completed source response, including an empty one, independently of item disposition and checkpoint movement. It never makes pending work look complete and is not advanced by a failed/timed-out/truncated poll. A quiet poll avoids cold backfill by retaining the source checkpoint, not by moving it to the current time. Late-visible updates are recovered by overlap/replay and deduplication.
- Isolate per-source errors and respect flood/rate budgets with backoff/jitter. A dependency outage leaves source progress unchanged; a single bad item does not starve other sources.
- Hold DB connections only for writes, never across Telegram calls. On shutdown persist only completed work/progress, never an artificial time-based checkpoint.

For `telegram.persistence=none`, these values are volatile only under the explicitly accepted loss/replay decision in section 5; do not imply durable recovery or silently create SQL tables. Event-driven reconciliation uses the same per-record dispositions and must not treat notification liveness as a polling checkpoint.

### Event-driven

- Register new/edit handlers and filter dynamic monitored sets efficiently.
- Persist update cursors/state if supported; otherwise reconcile missed new items on startup/reconnect with a cursor-based scan.
- An offline gap scan may not recover edits to old items; provide an explicit reparse remedy rather than pretending reconciliation is complete.
- Use connection liveness honestly. Do not query a nonexistent polling timestamp for an event-only worker.

A periodic reconciliation/watch pass may heal missed notifications and dynamic membership without becoming an undocumented full polling algorithm.

## 6. Normalization and persistence

Use one import-light normalizer for live objects and any selected stored raw mappings so live collection, exports, and backfills agree. Raw JSON/JSONB, SQL tables, and their migrations below apply only when `telegram.persistence=database`; persistence=none must document volatile or explicitly non-SQL storage instead of silently adding a database.

- Normalize queried fields and retain raw JSON/JSONB for unprojected fidelity when database persistence is selected.
- Store latest snapshot separately from edit/history where needed.
- Preserve source IDs, chat/channel identity, timestamps, permalink, type, text/caption, and relevant entities/metrics according to product needs.
- Handle source offsets/encodings correctly; Telegram entity offsets are UTF-16 code units, not Python code-point indexes.
- Keep raw data so linkages/projections can be re-derived, but treat it as sensitive.
- Diff volatile snapshots before rewrite where useful and batch writes.

If existing records need recomputation, use a separate streamed/idempotent operator backfill through the same extractor. Never run it silently from install/update.

## 7. Refresh, deletion, and partial reads

A one-time collection does not capture later edits/reactions. If required, define a bounded refresh schedule:

- Store next refresh/retirement state per item; taper frequency with age and cap work per pass.
- Fetch due items by stable ID rather than rescanning an ever-growing window.
- Use one authoritative clock and jitter for schedules.
- Refresh failure leaves the item retryable or explicitly quarantined and never advances a contiguous source checkpoint past it. A completed source poll may update liveness independently, including when no refresh is due; a failed poll advances neither checkpoint nor liveness.
- A missing item can result from transient/partial behavior; retire/delete only after a documented miss streak or authoritative proof.
- A timeout/outage abandons the pass and never advances miss/retirement incorrectly.

For voter/member/retraction-like sets, infer absence only from a fully drained authoritative read. A capped, cancelled, or shutdown-truncated page stores observations but marks incomplete and performs no mass retraction. Isolate one item’s sampling failure so it does not starve the rest.

## 8. Comments and linked objects

When comments/discussions or linked resources are needed:

- Discover and authorize/join the linked entity explicitly; a dialogs-only resolver may not see an unjoined group.
- Store parent/thread linkage and raw payload so unresolved linkage can be repaired offline.
- Avoid clobbering known author/link fields with NULL on a later partial update.
- Bound cache and DB work; do not pin a shared pool connection while resolving parents through Telegram.

## 9. Durable operator requests

Include this section only when `telegram.operator_requests=true`. Choose an explicit durable request store: SQL only with `telegram.persistence=database` and `database=true`, broker only with RabbitMQ selected, or another separately specified owned store. No store or migration is implied by Telegram bot mode alone. Long user-mode reparse/add/backfill operations belong to the Telegram-owning live service, not a second user-session CLI:

1. A Telethon-free CLI atomically writes a durable request with a caller-known idempotency key scoped by authenticated operator/tenant plus a contract-defined key namespace, an internal `request_id`, kind, target, requester, canonical payload identity, and initial `pending` state, then optionally notifies the service. Notifications are only latency optimization. Authorized identical retries return this record; changed operation/target/payload under the same scoped key conflict without mutation.
2. The owning service atomically claims an eligible request in one database transaction, using row locking/conditional update suitable for its store. A claim creates a fresh random `attempt_id`, a monotonically increasing `fencing_token`, owner instance, and bounded lease expiry, and returns that exact attempt to only one claimant. `pending`/`retry_scheduled` requests and expired running leases are eligible; terminal requests are never reclaimed. The database clock is authoritative for the SQL profile.
3. Every lease extension, progress snapshot, retry transition, and terminal result uses compare-and-swap on `request_id` plus the exact `attempt_id`, `fencing_token`, and expected `running` state. Exactly one affected row is required; zero rows means this attempt is stale and may perform no further mutation. Terminal states are immutable and never return to `running`. A status-only guard is insufficient because a replacement attempt is also `running`.
4. Execution is idempotent/resumable at named steps. The request ID plus logical step ID is the stable effect idempotency key across attempts; the attempt/fencing token identifies ownership, not a new logical effect. Check the fence before each durable transition and immediately before external work, and propagate it to any target that supports fencing. If a Telegram/external operation cannot be fenced or its response is lost, reconcile actual state before repeating an irreversible effect and retain an explicit `unknown` outcome rather than duplicating it.
5. The progress heartbeat performs no Telegram work, extends only its own live lease, and is cancelled/awaited before terminal compare-and-swap. A late heartbeat/progress/final write from an older attempt affects zero rows and cannot overwrite the replacement's progress or result.
6. Startup and periodic reconciliation—not notifications alone—find expired running leases and claim them with a new attempt/token. Restart never blindly resets `running` to `pending`, never reuses a fence, and never marks unfinished work complete. An old worker that resumes after its lease expired loses every later state transition even while its replacement is `running`.
7. CLI `requests` and `status --id` list/reattach with deterministic order, one-shot/wait modes, and clean unknown-ID/exit mapping. Every status/retry freshly authenticates and authorizes the operator in the key's scope before revealing or changing the recorded outcome. Ctrl-C/SSH loss stops only the tail; service work continues. Expose request/attempt/fence state and uncertain effects in the operator result without secrets.

The common durable-claim, external-effect, and delayed-attempt acceptance rules are in [BACKEND.md](BACKEND.md) and [TESTING.md](TESTING.md). Foreground diagnostic/export tools that do not use durable requests require `tmux`/`systemd-run` and document their own resume behavior.

> **Caution — final review #5, N09 (unresolved):** an expired lease remains eligible for renewal/finalization under the current owner-write predicate until a replacement actually claims it. The delayed-write test after takeover does not cover that interval. Decide whether expiry terminates ownership or merely permits takeover; for a hard deadline, check the unexpired lease at the authoritative store on every owner write and fence the external target or record uncertain effects. Test late renewal/completion after expiry but before reconciliation, then repeat after takeover.

## 10. Enablement and verification checklist

When enabled, add exactly the selected consequences:

- **Shared:** selected lazy adapter, one backend connection policy, bounded shutdown, and no Telegram package in backend shared import-light modules when the mode is disabled;
<!-- guard:telegram-bot-checklist -->
- **Bot only:** hash-locked aiohttp HTTP Bot API adapter, nonempty `{{TELEGRAM_BOT_TOKEN_KIND}}` secret input, and allowed numeric user configuration for privileged commands; for durable-effect commands, durable acceptance/disposition precedes a higher long-poll offset and `(bot identity, update epoch, update_id)` replay is idempotent across restarts; enforce the 24-hour retention warning, visible gaps and safe week-scale sequence reset without confirming a lower ID through a stale high offset; no Telethon, user-mode credential, phone/code prompt, login helper, user-session reset path, or general chat-history backfill;
<!-- endguard:telegram-bot-checklist -->
<!-- guard:telegram-user-checklist -->
- **User only:** `telethon>=1,<2` metadata plus an exact reviewed/tested 1.x hash-locked resolution; inspect built package metadata and use a synthetic candidate index to prove 2.x cannot resolve, then verify the deployed 1.x distribution matches the lock;
- **User credentials:** nonempty decimal `{{TELEGRAM_API_ID}}`, API hash/session secret kinds `{{TELEGRAM_API_HASH_KIND}}`/`{{TELEGRAM_SESSION_KIND}}`, staged-virtualenv login/reset path, and session connection ownership;
<!-- endguard:telegram-user-checklist -->
- **Collection only when selected:** polling/event tasks, normalization, source-specific cursor/liveness behavior, and selected refresh/comment handling; bot collection is update-only with explicit uncovered-history status, while an explicit-floor historical backfill requires user-mode MTProto credentials and authorized peer history access;
- **SQL only when `persistence=database`:** Telegram-owner migrations, asyncpg, DB credential, and snapshot/history/cursor storage as required; browser UI selection adds no migration credential;
- **Durable tools only when `operator_requests=true`:** explicit owned store, request/progress/status implementation, and recovery tests; RabbitMQ artifacts only when that feature is independently selected.

Test without real Telegram using strict fakes for the selected mode's auth failure, task isolation, flood waits, and bounded shutdown. Bot tests instantiate the real locked aiohttp adapter against a strict local HTTP Bot API fake, verify its token/request construction and timeouts, and run one permitted command plus one rejected actor; a permissive fake that accepts Telethon-only initialization is not evidence. Include an expired 24-hour backlog and a lower first ID after a week of update silence: the adapter must open a durable gap/new epoch without sending the stale high offset, accept the newly available command once, deduplicate exact cross-epoch redelivery by accepted-update/request evidence, and expose the unrecoverable interval. Bot-only metadata and lock contain no Telethon, user prompt/login/session, history-backfill promise, or unrelated SQL migration. User tests start login with no virtualenv/system Telethon/existing session, cancel, retry, and prove failed reset preserves a valid old session. For collection, cover normalization, UTF-16 entities, polling/event recovery, and partial pages; render bot update-only collection and user-mode authorized history backfill separately. For operator requests, restart after a claim, let a replacement become `running`, then delay the old attempt's progress and completion: both compare-and-swaps affect zero rows, the new result remains authoritative, periodic recovery works with notifications absent, and a repeated external effect is idempotent or explicitly uncertain rather than duplicated. Test import purity and secret replacement failure in both modes.

Before production completion of a Telegram implementation, exercise the reviewed selected real bot connection or user login, selected operation/reconnect, operator recovery where enabled, and disconnect. Never expose a real bot token or user session in test output. Documentation-only instantiation labels these external checks unrun rather than claiming them.
