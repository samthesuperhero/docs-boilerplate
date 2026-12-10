# Decisions

> Running, append-only log of decisions and directives — the project's committed
> "memory" (CLAUDE.md rule 1). **Newest first.** Keep entries short (ADR-style). When a
> later decision supersedes an earlier one, add a new entry and mark the old one
> superseded rather than deleting it.

## 2026-10-08 — `public_channels.py`: `status`/`requests` to re-attach after a disconnect

Follow-up to the live-tail work below. If an operator runs `add`/`set-parse-since`/`reparse` over
SSH and the connection drops (or they Ctrl-C), the enqueued work is **unaffected** — it runs in the
collector (a systemd service with no controlling terminal), keeps heartbeating progress onto the
request row, and, if the collector itself restarts mid-scan, `requeue_running()` + the idempotent
drain resume it. The only casualty was *observability*: the CLI had no way to re-attach its live
progress view, and `list` shows channels, not requests, so even the `request_id` couldn't be
recovered from the tool — the sole offered recovery was a raw `SELECT … FROM
public_channels_parser_reparse_request`.

Closed that gap, CLI-only (no schema change, no new grant — the CLI already connects as the
table-owning collector role):

- **`requests [--limit N]`** lists recent requests newest-first (id, status, kind + target, who/when;
  a running row shows its live snapshot), backed by a new read-only `pc.list_requests` / `_LIST_REQUESTS`.
- **`status --id REQUEST_ID [--wait|--no-wait]`** re-attaches to a request and tails it to completion
  (reusing `_tail_and_print` + the progress printer), prints an already-finished one's report at
  once, and with `--no-wait` prints a one-shot snapshot. A one-shot peek via `wait_for_report(timeout=0)`
  gives a clean "no such id" and avoids a misleading "waiting…" on a done request.

The old enqueue hints now point at `status --id N` instead of raw SQL. `scripts/README.md` gains a
"Surviving an SSH disconnect" section: `public_channels.py` is detach-safe (re-attach as above); the
**foreground** tools (`export_channel_posts.py`, `find_channel_id.py`, `inspect_messages.py`,
`backfill_hashtags.py`, `rename_hashtags.py`) are killed by SIGHUP on a dropped connection — run them
under `tmux`/`systemd-run`; the DB-only ones are idempotent (re-run), the export is not resumable
(always detach).

**Hardening (2026-10-09, pre-ship review).** A max-effort review of the above caught a correctness
bug and some rough edges, fixed before the feature's first commit:

- **`requests` rendered every `add` as `add ?`.** An `add` request's row keeps `channel_id` NULL for
  its *whole* lifecycle — the collector resolves the id into the `public_channels_parser_channel`
  table but never writes it back onto the request — so `username` is the row's only identifier, yet
  `_LIST_REQUESTS` had omitted it. Root cause: `_GET_REQUEST` and `_LIST_REQUESTS` hand-maintained
  overlapping column lists that drifted. Fixed by single-sourcing one `_REQUEST_COLUMNS` fragment
  into both (they can't drift again); the test fakes now **project** to the selected columns, so a
  dropped column fails a test instead of being masked by the full seeded dict.
- **Total order.** `_LIST_REQUESTS` now orders by `requested_at DESC, request_id DESC` — a
  `requested_at` tie was previously nondeterministic.
- **`requests --limit`** rejects a non-positive value with a clean `CliError` (a negative reached
  `LIMIT -N` → opaque asyncpg error; `0` silently fell back to the default).
- **`list_requests`** decodes only a running row's `report` (the one the listing renders), not all N.
- **`status`** feeds its one-shot peek into `_tail_and_print` as a seed row (`wait_for_report(first_row=…)`),
  so re-attaching no longer re-reads the row twice; the done/error→exit-code mapping is single-sourced
  in a `_print_terminal` helper, and the `status --id N` re-attach hint in a `_status_hint` helper.

## 2026-10-08 — `public_channels.py` live tail: progress heartbeat + `--wait`/`--no-wait`

A first `add` of a 4-year-old public channel ran a ~41-min full-depth backfill (full post history +
the whole linked discussion group). The CLI's old 30-min hard tail cap expired first and printed a
scary "still running" message, even though the request later finished cleanly — and the tail showed
**nothing** meanwhile (the `report` was written only once, by `finish`, at the end), so a long
backfill looked frozen.

Fix, two-sided (the CLI holds no Telethon session — it can only observe the collector's Telegram
work through the DB request row):

- **Collector** now runs a decoupled **progress heartbeat** per request: a background asyncio task
  (`_progress_heartbeat`) that every `progress_flush_seconds` (default 5s, host-tunable) snapshots
  the in-flight `report` onto the row via `pc.touch_progress` — an `UPDATE … SET report=…, updated_at=now() WHERE request_id=$1 AND status='running'`.
  It does **no** Telegram work, writes only the queue row (which the backfill never writes mid-run,
  so no row-lock contention), and is best-effort (swallows failures incl. `DBUnavailable`, which is
  a `BaseException`). `_execute_request` cancels+awaits it **before** the authoritative `finish`,
  and the `status='running'` guard makes a late write a no-op — so it can never race or clobber the
  terminal state. The heartbeat cadence is floored at 1s (`max(1.0, progress_flush_seconds)`) so a
  misconfigured `0`/negative knob can't become a tight write-loop. **Both** backfill phases stamp
  `report["time_range_from"]` as they scan (the comment phase seeded with the post phase's oldest, so
  it only lowers) — the tail's "back to <date>" is the true oldest instant scanned across posts AND
  comments and never jumps, while the channel watermark still tracks post depth only. The scan
  algorithm and final report shape are unchanged.
- **CLI** `wait_for_report` gained an `on_poll(row)` callback (and `_GET_REQUEST` now returns
  `started_at`); `scripts/public_channels.py` renders a single live status line (posts/comments
  scanned, new, edits, "back to <date>", elapsed) — overwritten in place on a TTY, throttled to a
  fresh line every 30s when piped. The 30-min cap is gone: `add`/`set-parse-since`/`reparse` now
  **wait until the request finishes** by default, with `--wait SECONDS` to bound the tail and
  `--no-wait` to enqueue and return at once. Ctrl-C still only stops the tail; the request runs on.
  Progress rendering is best-effort: a render error (a closed pipe under `… | head`, or a non-UTF-8
  stdout) is swallowed and `on_poll` dropped, so the tail still returns the terminal report.

## 2026-10-07 — Panel heartbeat: per-job liveness column (fixes event-driven job's false "DB down")

After deploying the `public_channels_parser` job, its panel showed a false "Database unreachable /
Collector unknown" and the service logged a traceback on every WS handshake/producer tick:
`heartbeat_sql` hard-coded `max(last_polled_at)` on `<prefix>_cursor`, but the event-driven
`public_channels_parser` cursor has **no poll column** — it stamps `last_event_at` (sql/0010). The
read raised `UndefinedColumnError`; `read_heartbeat` caught it and (by design) degraded to
`db_ok:false`, so the badge read "unreachable".

Fix: `JobDescriptor` now carries a `liveness_column` (default `last_polled_at`; `last_event_at` for
the event-driven job), validated as a safe identifier and threaded into the query by the WS handshake
and the producer loop. Event-driven liveness is thus "last event within threshold" — imperfect
during quiet periods but honest and non-crashing. Verified read-only against prod: the fixed query
runs and returns `db_ok:true` (all-null while the job has no channels yet), so the badge shows
"reachable".

(Separately, the panel's live-connection "lost/restored" flapping was root-caused to a **frontend
reconnect race** in `web/front/app.js`, independent of the backend: `connectSocket` resets
`closingDeliberately=false` before the *old* socket's async `close` event fires, so a deliberate
close — on a job switch or a reconnect — is mis-read as a drop and schedules a phantom reconnect,
a self-sustaining loop that starts on the first job switch and persists across switches (even back
on a healthy job). Lowering the heartbeat cadence 10s → 2s on prod did not help (confirming it is
not a cadence/idle issue), so cadence was left at 10s. The fix belongs to the frontend stream.)

## 2026-10-06 — Second job `public_channels_parser`: event-driven, comments, CLI-reparse

The owner wants a second collector job that parses **public channels the account only subscribes
to** (not admin), fundamentally different from the poll-based `fonbet_channels_monitor`. Boilerplated
end to end (`src/tgagent/jobs/public_channels_parser.py`, shared `src/tgagent/public_channels.py`,
`scripts/public_channels.py`, `sql/0010`–`0012`, registry + descriptor, tests).

- **Event-driven, no scheduled parsing.** The job subclasses `Job` (the documented event-driven
  shape), registers one `events.NewMessage` + one `events.MessageEdited` handler (unfiltered;
  filters each `event.chat_id` against the in-memory monitored set, which is dynamic), and
  `await`s stop. Fonbet's age-stepped re-poll loop is **not** ported. Reaction/comment-count drift
  between edits is accepted; the remedy is a manual reparse (below), never a timer.
- **`views` dropped (owner directive).** The account is not a channel admin, so the Telegram post
  view count is excluded from every table; all other stats (`forwards`, `reactions`, the discussion
  `comments` count) are modelled like fonbet. Latitude taken on requirement (a): the columns are
  *omitted*, not kept-unused. `hashtags` IS stored (free from the shared normalizer; avoids a later
  backfill), but its GIN index and the dashboard views are deferred.
- **Comments captured in full.** Each channel's linked **discussion supergroup** is joined and its
  NewMessage/MessageEdited hooked; individual comments + their edit history are stored
  (`_comment`/`_comment_edit`), linked to the parent post via a `_comment_thread` map
  (`reply_to.reply_to_top_id` + the root's `fwd_from.channel_post`, resolved via
  `GetDiscussionMessage` on a miss). Raw is always stored so linkage is re-derivable offline.
- **Per-channel `parse_since` floor + watermark.** A nullable per-channel column (NULL = full
  depth), CLI-managed; `history_parsed_since` records how far back history is actually parsed.
  Lowering the floor (or setting full) enqueues a backfill of the newly-included range; advancing it
  to the right stores the value and **deletes nothing**.
- **Offline recovery = cursor-based reconciliation, not a poll timer.** A `StringSession` does
  **not** persist Telethon's update state across a restart, so `catch_up()` can't replay a downtime
  gap; the job therefore forward-fills each (channel, stream) from a stored cursor on startup and on
  a reconnect edge. A `min_id` catch-up recovers missed *new* posts/comments but not missed *edits*
  to older posts — a manual reparse is the remedy (see `docs/TELETHON-CHANNEL-READS.md`). The one
  periodic task is a ~25 s connection-liveness probe (no parsing on a timer; it also picks up CLI
  channel add/remove).
- **Reparse is CLI-triggered; the LIVE collector executes it (NOT the web tier).** The collector
  owns the single MTProto session (AUTH_KEY_DUPLICATED), so a standalone CLI cannot use Telethon
  while the service runs. `scripts/public_channels.py` (telethon-free) writes a durable request row
  to `_reparse_request` and NOTIFYs; the collector drains the queue (LISTEN/NOTIFY + a startup drain
  for requests enqueued while it was down), does the backfill, and writes a detailed JSONB report the
  CLI tails and prints. The **same queue** serves `add` (resolve @username → join channel +
  discussion → backfill), `parse_since_backfill`, and `reparse` (depth week/month/quarter/year/full,
  **hard-limited by `parse_since`**). The web tier is deliberately uninvolved — no endpoint, no
  grant — **superseding** the original request's "web-panel admin" wording. (The report row is
  readable by the web role via existing SELECT defaults, so a future read-only panel view needs no
  new grant.)
- **Web descriptor minimal.** A second `JobDescriptor` (`public_channels_parser`) ships only an
  `overview` section — the dashboard views and per-job panels are deferred — so the selector shows
  two jobs without dead nav. `assert_descriptors_cover` keeps registry/descriptor in sync.
- **Max-review hardening (same change, before first commit).** A max-effort `/code-review` of the
  boilerplate found a cluster of defects; all are fixed in this commit, with regression tests:
  - *Public poll votes were never stored.* `_sample_votes` bound a Postgres array **literal string**
    to a `$4::smallint[]` param — asyncpg's array codec rejects a `str`, so every vote write raised
    and was swallowed as a best-effort warning. It now binds the Python **list** of indexes directly,
    increments the `poll_votes_sampled` report counter, and reconciles retractions on a
    **fully-drained** read only (fonbet's rule — a capped or shutdown-truncated sample flips nobody).
  - *A DB blip could permanently kill a background loop.* `DBUnavailable` is a `BaseException`, and
    the command-queue / liveness-watch tasks run detached under `run()` (unsupervised), so one
    transient DB error silently killed reparse/add execution — or no-restart channel pickup — until a
    service restart. Both loops now catch `DBUnavailable` and continue; the ~25 s watcher also pokes a
    re-drain **every tick**, so a missed NOTIFY or a silently-dropped listener self-heals within one
    interval (the listener is now a latency optimisation, not a correctness dependency).
  - *Discussion-group auto-join was dead on `add`.* It joined the linked group via a dialogs-only
    `resolve_channel`, which cannot see a group the account has not joined yet → comments were never
    collected for a freshly added channel. It now joins via the entity carried in the
    `GetFullChannelRequest` response (which has the access hash).
  - *A pool slot was held across Telegram round-trips.* `_resolve_parent` now takes its own
    short-lived connections for the thread-cache read/write instead of borrowing the caller's across
    `get_messages`, so a thread-root miss can't starve the shared pool (`max_size=5`).
  - Smaller: a shutdown-truncated reparse is left `running` to resume (not a misleading `done`); a
    comment re-store `COALESCE`s `author_id` (no NULL-clobber of a known author); one unresolvable
    channel no longer forces a full reload every watch tick; `_bare_id` moved inside the event guard.

## 2026-10-06 — Per-user job access: max-review hardening (web tier)

A max-effort `/code-review` of the per-user job-access change (entry below) found no crash or
auth-bypass, but several behavioural footguns and two doc drifts. Fixes applied in the same change:

- **Admin match is now EXACT, not case-folded.** `is_admin` folded case while the credential store
  is exact-match, so a restricted account an operator named `Admin`/`ADMIN` silently became a
  superuser (its stored grant ignored). The bypass is now the exact login `admin`. **Supersedes** the
  "(case-insensitive)" wording below.
- **Legacy (grant-less) records resolve to FULL access, not lockout.** A three-field `web-users`
  record now parses with a `jobs=None` sentinel that `access.permitted_jobs` resolves as every
  registered job, and `format_users` round-trips it as three fields (still no file rewrite).
  Previously it parsed as *no jobs* — fine for the admin (bypass) but a silent lockout for any
  pre-existing **non-admin** user on upgrade. **Supersedes** "parses as no jobs granted" below. An
  explicit empty grant (`name:salt:hash:`) still means no access.
- **The install first-user seed grants every job.** The seed shelled `useradd` with no `--jobs`, so a
  first user named anything but `admin` was created locked out of the whole panel. It now passes
  `--jobs <all registered>` (harmless if named `admin`; narrow later with `usermod`).
- **The WebSocket re-checks the grant each tick.** The heartbeat producer now asks the hub to drop
  any socket whose user may no longer open its job (grants read fresh, as everywhere), so a
  revocation mid-connection stops the cadence within one interval instead of lasting the socket's
  life; the hub tracks each socket's user for this. Liveness-only, but it should not outlive the grant.
- **Root CLI flag hygiene.** `useradd`/`usermod`/`passwd` now register only their own flags (a
  wrong-subcommand flag is an argparse error, not silently ignored), and `usermod --jobs`/`--clear`
  are mutually exclusive (a contradictory pair is rejected, not silently one-wins).
- **Cleanups:** one request-aware `reqparse.resolve_job_for_request` is the single `?job=` authz
  choke point (was copy-pasted across four handlers); one `default_permitted_job` defines "the user's
  default job" for both `resolve_job` and `/api/jobs`; `usercli` reuses `webusers.parse_jobs`;
  `docs/WEB-ADMIN.md`'s `?job=` endpoint lines were corrected to the per-user semantics.

## 2026-10-06 — Per-user job access in the web panel (web tier)

The owner wants panel users restricted to only the jobs they may see, enforced on **both** tiers —
the UI must not render an inaccessible job, and the backend must return no data for one. Since jobs
are a code concept (no `jobs` table) and panel users are a `0400` secret file (no users table), the
access map is kept **with the user, in that file** — not a new file and not the DB.

- **Storage: a fourth field on the `web-users` record** — `login:salt:hash:job1,job2`. A legacy
  three-field record parses as *no jobs granted* (backward compatible, no file rewrite needed).
  *(Amended 2026-10-06, see above: a legacy record now resolves to full access, not no-access.)* The
  grant is read **fresh per request** (nothing in the session cookie), so a change takes effect
  immediately — the same immediacy as the credential store. **Rejected:** a `webadmin`-schema DB
  table (the blessed future home for web-owned data) — it would add the first web migration, a grant,
  and a DB dependency to the currently DB-free `/api/jobs`, for data that belongs beside the
  credential; revisit if access control grows richer (audit, per-view, expiry).
- **Policy: the login `admin` (case-insensitive) is a superuser** with access to every registered
  job; every other user sees only its explicit grant (a new user: none). *(Amended 2026-10-06, see
  above: the match is now EXACT, not case-insensitive.)* The bypass is a **username
  rule** (`tgagent_web.access.is_admin`), not a stored role — the deployed single user is named
  `admin`, so nothing breaks on rollout; the install seed still *prompts* for the name. A grant is
  intersected with the live registry, so a stale/removed job name can never grant access.
- **Forbidden is indistinguishable from unknown (`400`), no `403`.** A `?job=` naming a job the user
  may not access raises the same "Unknown job" error as a non-existent one, so the panel never
  reveals that a job outside the user's grant exists. Enforced at the one choke point
  `reqparse.resolve_job(raw, allowed)` (every data endpoint + the WS handshake) and, separately, by
  filtering `GET /api/jobs` to the permitted jobs.
- **Frontend needs no code change.** `/api/jobs` is the single source for the selector and nav, so
  filtering it server-side hides inaccessible jobs; a stale remembered job falls back to the returned
  `default`, and a forged `?job=` gets the `400`. (A user granted **zero** jobs gets
  `{"jobs":[],"default":""}`; a clean "no access" state is a later `web/front` nicety.)
- **Management: root-run CLIs** — `useradd --jobs a,b,c` (create with a grant), `usermod <login>
  (--jobs … | --clear)` (set a grant, no password change), `passwd` (preserves the grant). Each
  validates job names against the registry and prints the valid ones on a bad one. New module
  `tgagent_web.access`; `webusers` now carries a `UserRecord(stored, jobs)`. Unit- and HTTP-tested
  (`test_access.py`, `test_webusers.py`, `test_usercli.py`, `test_jobs_api.py`); contract updated in
  `docs/CONTRACTS.md` §4 and `docs/WEB-ADMIN.md`.

## 2026-10-04 — Per-job WebSocket heartbeat: the hub fans the steady cadence out by job (web tier)

Completes the job-aware panel's one deferred gap. The previous job-aware change (below) scoped a
client's **immediate first** heartbeat to its `?job=`, but the steady producer still broadcast the
**default** job's liveness to every client — a latent wrong-output the moment a second job exists,
flagged as the single finding of that change's max-effort `/code-review`. Now the cadence is
**per-job**.

- **Hub tracks each client's job group.** `Hub` keys clients by the job **name** they joined with
  (`add(ws, group)`), exposes the distinct active `groups()`, and gains `broadcast_to(group, msg)`
  beside the generic `broadcast` (still the all-clients seam for a future NOTIFY feed). The
  server-only `table_prefix` is **never** used as the key or sent in a frame — the name is the
  allow-list key already used everywhere.
- **Producer reads per active job.** `heartbeat_loop` dropped its single `prefix` arg; each tick it
  iterates `hub.groups()`, resolves each via `get_descriptor`, runs `read_heartbeat` **once per job
  that has a connected client**, and `broadcast_to`s that job's sockets. `routes.heartbeat_ws` joins
  the hub as `add(ws, job.name)`; the first-frame-before-join single-writer invariant is unchanged.
- **Frame shape unchanged** (`{type, ts, payload}`) and **no `web/front` change**: today's frontend
  connects without `?job=` (one job, == default), so behavior is identical; the fix matters once a
  2nd `JobDescriptor` + the selector UI exist (the client reconnects with the new `?job=` on switch).
- Unit-tested in `web/back/tests/test_heartbeat.py` (per-job fan-out, missing-descriptor skip, no
  active groups) and extended `test_hub.py` (`groups`, `broadcast_to` isolation). Contract updated in
  `docs/CONTRACTS.md` §4 and `docs/WEB-ADMIN.md`.

## 2026-10-04 — Web panel becomes job-aware: shared descriptor registry + validated `job` param (web tier)

The owner wants the panel to carry a **job selector** that drives the left nav and each section's
data per selected job (today it hard-assumes the single job `fonbet_channels_monitor`). The crux:
**"job" is a code concept, not data** — jobs are a hardcoded registry (`src/tgagent/jobs/registry.py`),
each owns name-prefixed tables (`fonbet_channels_monitor_*`), and there is **no `jobs` table / no
`job_id`**. So a selector had nothing to enumerate; the enabling plumbing had to be built first. This
change is **backend + contract only** — the selector UI and the data-driven nav live in `web/front/`
(Design-owned stream), which consumes this contract (per the two-stream isolation).

- **Jobs discovered via a shared, telethon-free descriptor registry.** New
  `src/tgagent/jobs/descriptors.py` (mirrors `monitoring.py` — import-light, imported by **both**
  tiers off the checkout `src/`): frozen `JobDescriptor(name, label, table_prefix, sections)` +
  `SectionDescriptor(view, label, admin)` and a `JOBS` tuple (one entry today, reproducing the static
  nav). Keeps "jobs are code"; **no schema change**. The web backend never imports a runnable job
  module (a test pins that importing `descriptors` pulls in no telethon); added to the web tier's
  `code_paths`.
- **Per-job nav/sections + a validated `job` param.** New `GET /api/jobs` returns
  `{"jobs":[{name,label,sections:[{view,label,admin}]}],"default":"<name>"}` straight from `JOBS`
  (auth-gated; **`table_prefix` never exposed** — storage detail; `admin` is a cosmetic hint, real
  enforcement stays server-side). Every data endpoint (`/api/channels`, export, `/api/dash/*`,
  `/api/ws` at handshake) takes an optional `?job=<name>`: **absent ⇒ the default (first) job** so the
  current frontend works unchanged; a known name ⇒ that job; an unknown name ⇒ `400`. The resolved
  descriptor's `table_prefix` (**never the raw request value**) is interpolated into the SQL the same
  safe way the MSK-month bound is (all user values stay on bind params `$1..$3`); the prefix is also
  constrained to `[a-z][a-z0-9_]*` at construction (defence-in-depth). The `queries.py` SQL constants
  became prefix **builder functions**; the readers gained a `prefix` arg.
- **Registry/descriptor sync enforced.** `build_jobs` asserts every runnable job has a descriptor
  whose `table_prefix` equals its name — adding a job without a web descriptor fails collector startup
  (and the smoke test) rather than silently dropping it from the panel.
- **WS cadence.** `?job=` scopes a client's **immediate first** heartbeat; the steady broadcast still
  reports the **default** job to every client (a per-job cadence would fan the hub out by job — not
  needed yet). *(Superseded 2026-10-04 by "Per-job WebSocket heartbeat" above — the cadence is now
  per-job.)*
- Unit-tested in `web/back/tests/test_jobs_api.py` (shape/default/401, scoping, prefix-in-SQL,
  unknown→400, import purity) and `tests/test_job_descriptors.py` (helpers, prefix guard, sync).
  Contract in `docs/CONTRACTS.md` §4 and `docs/WEB-ADMIN.md` (Multi-job model).

## 2026-09-30 — Dashboard hashtag lane endpoint `GET /api/dash/hashtags/channel-monthly` (web tier)

The frontend stream added the Dashboard's hashtag-distribution lane (F — per-channel ranked bars) and
declared its data source in `web/front/FRONTEND.md`: a second dataset, `GET
/api/dash/hashtags/channel-monthly`. The backend wires it as a straight, session-gated read of the
**existing** SQL view 0008 (`fonbet_channels_monitor_dash_channel_hashtag_monthly`) — no new view.

- **Shape.** `{"rows":[{month_msk:"YYYY-MM", channel_id, channel_name, tag, messages, views}]}` — the
  **hashtag-grain sibling** of `/api/dash/channel-monthly`: same month × channel grain plus a single
  `tag` (view 0008's `tag_count = 1` branch, its 1-element `hashtags[1]` surfaced as the scalar `tag`,
  `#`-prefixed and lowercased). A multi-tag post contributes to **each** of its single tags; untagged
  posts and multi-tag combination rows (`tag_count` 0/2/3) are excluded. `month_msk`, the
  `channel_id` filter, and the `since`/`until` **whole-MSK-month overlap** bounds are identical to
  0009's query (same session-`TimeZone`-independent `month_start` anchor).
- **Reuse.** Both dashboard handlers now share one body (`_dashboard_rows` in `dash.py`): the same
  optional `(channel_id, since, until)` parse (shared `reqparse.py`, int64 guard), the same auth
  (`/api/*` session gate, any signed-in user, no admin), and the same error posture — transient →
  `DBUnavailable` → `503`; a non-transient read error (missing view/grant) → the same `503` envelope,
  never a raw 500. `read_channel_hashtag_monthly` added to `queries.py`, routed in `routes.py`,
  unit-tested in `tests/test_dash.py`. Below the handler the two queries also share the extracted
  `_MSK_MONTH_BOUNDS` SQL fragment (the whole-MSK-month bound — so the lanes can't disagree on which
  months a range spans) and both readers delegate to one `_dash_rows` acquire/fetch helper; a
  `test_dash.py` wiring assertion pins each route to its own view.

## 2026-09-29 — nginx serves static assets `no-cache` (revalidate every request)

The web SPA is frameworkless with no build step, so its asset filenames
(`index.html`, `app.css`, `app.js`, `/vendor/apexcharts.min.js`, favicons) are **not
content-hashed** — nothing forces a browser to pick up a changed file after a deploy. Fix: the
static `location /` in `web/nginx/tgagent.samthesuperhero.ru.conf` now sets `Cache-Control:
no-cache`, so the browser must revalidate against nginx's `ETag`/`Last-Modified` on every
load/open/reload (cheap `304` when unchanged; **not** `no-store`, which would forbid caching
and force full re-downloads).

- **Scoped to static, not server-wide.** The header lives in `location /`, leaving `/api/*`
  proxy responses untouched. Consequence of nginx's `add_header` non-inheritance: once a
  location declares any `add_header`, it stops inheriting the server block's — so the four
  security headers (HSTS, `nosniff`, frame-`DENY`, referrer) are **re-asserted inside**
  `location /` to keep them on static responses. Documented in WEB-ADMIN §nginx.

## 2026-09-28 — Dashboard chart-data endpoint `GET /api/dash/channel-monthly` (web tier)

The frontend stream grew the panel's Dashboard into an analytics view (per-channel monthly charts)
and declared its data source in `web/front/FRONTEND.md`: a single `GET /api/dash/channel-monthly`.
The backend wires it as a straight, session-gated read of SQL view 0009
(`fonbet_channels_monitor_dash_channel_monthly`) — `web/back/src/tgagent_web/dash.py` +
`read_channel_monthly` in `queries.py`, routed in `routes.py`. No new view; the endpoint maps 1:1 to
0009.

- **Shape.** `{"rows":[{month_msk:"YYYY-MM", channel_id, channel_name, messages, views, reactions,
  comments}]}`; `month_msk` is `to_char(make_date(year, month, 1), 'YYYY-MM')` off the view's MSK
  calendar `(year, month)`. `comments` is the view's already-`COALESCE`d `0` (this totals grain does
  **not** distinguish disabled-vs-zero, unlike the declared-but-unbuilt `/api/dash/monthly`).
- **`since`/`until` = whole-MSK-month overlap, a deliberate divergence from the export.** The export
  filters individual posts on exact MSK **day** bounds; this view is month-grained and cannot split a
  month, so a month is returned **in full** if it holds any day in `[since, until]` (`since` keeps the
  month containing it and later; `until` the month containing it and earlier — both anchor to an
  explicit `AT TIME ZONE 'Europe/Moscow'` instant, never a session-`TimeZone`-dependent
  month-interval add). The UI passes neither today (it fetches all and filters
  client-side); the params exist for parity/other callers. Documented in CONTRACTS §4 / WEB-ADMIN.
- **Reuse & consistency.** Auth is the existing `/api/*` session gate (any signed-in user, no admin);
  `channel_id`/date parsing and the int64 guard live in a shared `reqparse.py` both handlers
  import; a transient read →
  `DBUnavailable` → `503`, a non-transient read error (missing view/grant) → the same `503` envelope
  (never a raw 500) — identical posture to the export handlers. Unit-tested in `tests/test_dash.py`
  over the fake asyncpg pool (SQL formatting/bounds validated against the live view's catalog shape).

## 2026-09-22 — Per-channel per-calendar-month TOTALS view (no hashtag dimension)

Owner request: a view that aggregates message / view / reaction / comment counts **per channel per
calendar month**. `sql/0009_fonbet_channels_monitor_dash_channel_monthly.sql` adds a **new** view
`fonbet_channels_monitor_dash_channel_monthly`. The hashtag views (0006–0008) are untouched.

- **Plain totals, no hashtag dimension.** Columns
  `channel_id, channel_name, year, month, messages, views, reactions, comments, month_start` — the 0008
  shape minus `hashtags`/`tag_count`. It reuses 0008's `collapsed` album-fold CTE, then groups only by
  `(channel_id, year, month)`.
- **Each logical post counted exactly once — the reason this view exists separately.** The hashtag
  views' buckets OVERLAP (a 2-tag post lands in the pair row and in both single-tag rows), so those
  views can't be summed to a per-channel total. This view has one row per `(channel, month)` with no
  overlap, so it IS the clean per-channel monthly total.
- **Month dimension identical to 0008.** `year`/`month` integers from `EXTRACT(… AT TIME ZONE
  'Europe/Moscow')` plus a `month_start` `timestamptz` from `date_trunc('month', min(m.posted_at),
  'Europe/Moscow')`, all off the same `min(posted_at)` (named IANA zone, never a fixed +3); album's
  month = its earliest member's; bucket derived once per logical post inside `collapsed`.
- **Grain/metrics from 0008** (album group-max then sum; `messages` = logical posts; `COALESCE(...,0)`;
  current snapshot only; `channel_name` = `COALESCE(NULLIF(ch.title,''), ch.username, id::text)`).
- **CREATE OR REPLACE VIEW** (brand-new object, whole-file re-run is a no-op); collector-owned in
  `public`, no extra `GRANT` (panel role reads via existing SELECT default privileges).
- **Reconciliation verified** against live `tgagent`: summing the view over all months per channel
  reproduces an independent all-time per-channel collapse exactly — 5 channels, 0 mismatches on
  messages/views/reactions/comments, same channel set both sides.

## 2026-09-22 — Monthly hashtag-combination rollup: a per-calendar-month sibling view (Moscow boundaries)

Owner request: the same analytic cut as `fonbet_channels_monitor_dash_channel_hashtag` (0007), but
counting messages/views/reactions/comments **per calendar month** instead of over all history.
`sql/0008_fonbet_channels_monitor_dash_channel_hashtag_monthly.sql` adds a **new** view
`fonbet_channels_monitor_dash_channel_hashtag_monthly` — 0007's logic verbatim (the `collapsed`
album-fold CTE + the four `tag_count` branches) with one added dimension. The 0007 view is untouched.

- **The month dimension is `year` + `month` integers, plus a `month_start` `timestamptz` (owner's
  choice).** The two `int` columns are inserted after `channel_name`; `month_start` — the first instant
  of the Moscow month, `date_trunc('month', min(m.posted_at), 'Europe/Moscow')` (e.g.
  `2026-02-01 00:00:00+03`) — is **appended at the end**, so a consumer can key off the integers or off
  one time-axis value:
  `channel_id, channel_name, year, month, hashtags, tag_count, messages, views, reactions, comments, month_start`.
  It is a `timestamptz` **with tz** by request (deliberately not a tz-naive `date`, not a `"YYYY-MM"`
  string), a redundant re-encoding 1:1 with `(year, month)` — this extends the original "just two ints"
  cut rather than replacing it. Appended, not placed beside `year`/`month`, so the view keeps upgrading
  in place under `CREATE OR REPLACE`, which can only add view columns at the end.
- **Moscow calendar boundaries.** `year`/`month` come from `EXTRACT(… FROM min(m.posted_at) AT TIME
  ZONE 'Europe/Moscow')` and `month_start` from `date_trunc('month', min(m.posted_at),
  'Europe/Moscow')` — the project's SQL timezone convention (named IANA zone, never a fixed +3); the
  same `min` and zone drive all three, so `month_start`'s Moscow year/month are exactly `year`/`month`.
  Verified at the boundary: a post at `2026-01-31 22:00 UTC` buckets into February, and `2025-12-31
  21:30 UTC` rolls into January **2026** (the year advances with the month).
- **Bucket derived once per logical post, inside `collapsed`.** From `min(m.posted_at)`, so the month
  stays aligned with the max-collapsed metrics and is DEFINED as the earliest member's month. Album
  members' `posted_at` values are near-identical but need not be equal; an album spanning a calendar
  boundary is bucketed wholly into the earlier month, attributed as one unit rather than split.
- **Grain/metrics unchanged from 0007** (album group-max then sum; `messages` = logical posts;
  `comments` `COALESCE(...,0)`; current snapshot only; sorted+deduped `hashtags`; untagged `IS NULL`).
- **CREATE OR REPLACE VIEW** (brand-new object, whole-file re-run is a no-op); collector-owned in
  `public`, no extra `GRANT` (panel role reads via existing SELECT default privileges).
- **Reconciliation verified.** Summing the monthly view over all `(year, month)` — equivalently over
  `month_start` — reproduces 0007's all-time totals for every `(channel_id, tag_count, hashtags)`
  exactly: 133 rows each side, 0 mismatches against live `tgagent` data (re-checked with `month_start`
  present — every row's `month_start` is an exact Moscow month boundary and agrees with `year`/`month`).

## 2026-09-22 — The hashtag backfill is a manual operator step; install/update never runs it

Owner directive: recomputing existing rows after a schema change — the `hashtags` backfill
(`scripts/backfill_hashtags.py`) and any tool like it — is a **100% manual** step run by hand by the
admin. Install/update must **never** run it. This reverses the "runs automatically … on the deploy
that applies 0005" decision below.

- **What changed.** `provision_extra.run` no longer calls the backfill; the post-provision hook now
  does exactly two things — DB migrations, then the interactive session mint. The `_backfill_hashtags`
  helper and its tests are removed. `scripts/backfill_hashtags.py` itself is unchanged — it stays the
  purpose-built, idempotent, DB-only tool the operator runs by hand (it already lived under `scripts/`,
  documented run-by-hand in `scripts/README.md`, "not install/update tooling").
- **Why it was safe to remove now.** A latent path bug had the hook invoke
  `{service_root}/backfill_hashtags.py` while the script lives at `scripts/backfill_hashtags.py`, so the
  "automatic" backfill had in fact **never executed** — it only logged a best-effort WARNING and moved
  on. Removing the step matches both the owner directive and the actual runtime behaviour.
- **Operational consequence.** After deploying a migration that adds or reshapes a column historical
  rows need, the admin fills those rows by running `scripts/backfill_hashtags.py` themselves. Migrations
  still record a change so the service restarts; the backfill is decoupled from that.

## 2026-09-22 — Hashtag-combination rollup: extend the per-channel view with pairs, triples, and an untagged bucket

Extends `fonbet_channels_monitor_dash_channel_hashtag` (the 2026-09-17 view) with the hashtag
*combination* rollup that entry deferred (the retired 0004 `_hashtag_combos` role), now built on the
stored `hashtags text[]` column. `sql/0007_fonbet_channels_monitor_dash_channel_hashtag_combos.sql`
adds three `UNION ALL` branches to the existing single-tag one — hashtag **pairs**, **triples**, and a
per-channel **untagged** bucket — and reshapes the output so all buckets share one shape.

- **Scope grows to combinations; single-tag counting is untouched.** The single-tag branch keeps its
  exact `collapsed` CTE + `CROSS JOIN LATERAL unnest` + `GROUP BY tag` — counts/sums are byte-for-byte
  the 0006 values. Pairs/triples are logical posts with exactly 2 / 3 distinct tags; posts with 4+
  distinct tags contribute to the single-tag rows only (no combination row). Combinations bounded to
  pairs and triples per the owner's request.
- **Output reshape.** The scalar `hashtag text` becomes `hashtags text[]` and a new `tag_count`
  (0/1/2/3) is inserted right after it → `channel_id, channel_name, hashtags, tag_count, messages,
  views, reactions, comments`. A single-tag row is a 1-element array; the untagged bucket is `NULL`.
  Consumers filter buckets on `tag_count`; those buckets overlap under `hashtags @> ARRAY['#x']`, so a
  tag rolls up by summing WITHIN a single `tag_count` (summing it across buckets double-counts its
  posts). This changes the single-tag branch's *projection* (scalar → 1-element array, add `tag_count`),
  unavoidable because `UNION ALL` needs a shared column list and the owner asked for the array+count
  shape; its *aggregation* is unchanged.
- **Canonical, alphabetically sorted combinations.** `collapsed.hashtags` is
  `array_agg(DISTINCT lower(tag) ORDER BY lower(tag))`, so each post's tags are lowercased, de-duped, and
  sorted; the explicit `ORDER BY` makes that sort contractual rather than leaning on the DISTINCT
  aggregate's implicit de-dup sort — ascending by code point under the required `C.utf8` *collation*
  (`LC_COLLATE`, not the ctype, governs sort order; Latin before Cyrillic). That sort is load-bearing:
  `{#спорт,#марафон}` and `{#марафон,#спорт}` become the same array, so `GROUP BY c.hashtags` rolls the
  combination up regardless of author order.
- **DROP + CREATE, not CREATE OR REPLACE.** Renaming a column, changing its type, and inserting one
  mid-list are all outside what `CREATE OR REPLACE VIEW` allows (it only appends trailing columns), so
  0007 uses `DROP VIEW IF EXISTS` + `CREATE VIEW` (plain `DROP`, no `CASCADE` — nothing depends on the
  view; `web/back/queries.py` doesn't reference it). Idempotent as a pair, and the runner applies it
  once via the ledger anyway.

## 2026-09-20 — Silent hashtag rename map: fold source-side typos/variants to canonical tags

Channel authors misspell hashtags (`#днирожденя`, `#proservise`/`#просервис`, `#проспорт`) and mix
singular/plural (`#конкурс`/`#конкурсы`, `#мероприятие`/`#мероприятия`); the posts aren't ours to
edit, so a curated rename table normalizes them **in tgagent** on the way to the DB. This is a
deliberate, curated divergence from the source's own tags, for analytics sanity.

- **Where it lives / where it runs.** A frozen `_HASHTAG_RENAMES` map plus `apply_hashtag_renames()`
  in `src/tgagent/messages.py`, called at the end of `hashtags()` — the single telethon-free extractor
  every write path already funnels through. So the live collector, the export tool, and the raw-JSONB
  backfill (`scripts/backfill_hashtags.py`) all agree; crucially, none can *revert* a rename by
  recomputing (the reason it lives inside `hashtags()` and not in the job's write path). It is layered
  on top of the source-faithful `hashtags_from_text`/`hashtags_by_regex`, which are unchanged.
- **Map is code, not config.** Developer-curated correctness data → a code constant shipped by
  redeploy, per this project's "retune = redeploy" convention; not an operator INI knob and not a
  bundled JSON file (no bundling precedent). Grow the map by editing the constant and committing.
- **Semantics.** Case-insensitive (keys casefolded, matched against each tag's casefold, so
  `#Proservise`/`#ПРОСЕРВИС` map); a single pass, no chaining (no canonical value is itself a key);
  de-dup runs **after** renaming, since a rename can collapse two source tags onto one
  (`#proservise` + `#просервис` → one `#proservice`). Includes the two singular→plural merges.
- **History.** New/re-polled posts are renamed at ingest immediately on deploy. Existing rows are
  fixed by a dedicated `scripts/rename_hashtags.py` — DB-only (no MTProto, service need not stop),
  idempotent, `--dry-run`; it reads the stored `hashtags` array directly (not `raw`) and rewrites both
  `fonbet_channels_monitor_message` and `..._message_edit`. It is the cheap, purpose-built tool to
  re-run whenever the map grows. Stored shape is unchanged; `_dash_channel_hashtag` keeps `lower()`ing
  on top, so rename and view-time lowercasing compose.

## 2026-09-17 — First post-0005 dashboard view: per-channel totals per unique (lowercased) hashtag

The first view rebuilt against the stored `hashtags text[]` column (the rebuild promised when 0005
retired the 0004 views). `sql/0006_fonbet_channels_monitor_dash_channel_hashtag.sql` adds a read-only
view `fonbet_channels_monitor_dash_channel_hashtag`: one row per (channel, hashtag) with the per-tag
totals `messages` / `views` / `reactions` / `comments`, plus `channel_name`.

- **Scope: single hashtags only.** Hashtag *combinations* (the old `_hashtag_combos` role) are a
  deliberate next step; this view answers "how does each individual tag perform in each channel".
- **Unique to the extent of lowercasing.** The hashtag is `lower()`ed (leading `#` kept), so
  `#Праздники` and `#праздники` fold into one row; lowercasing happens *before* per-post de-dup so a
  post carrying both spellings is counted once. Distinct scripts do **not** fold at the view level.
  *(Superseded 2026-09-20 for the `#prosport`/`#проспорт` example: the curated rename map now folds
  that pair to `#prosport` at ingest — see the 2026-09-20 entry above — so it no longer reaches this
  view as two tags. The view's own rule, lowercase-only with no cross-script folding, still holds.)*
- **Reuses the 0004/export album-collapse convention.** Album members (shared `grouped_id`) fold into
  one logical post; each metric is the group-**max** (an album's views differ across members — summing
  would inflate reach ~9x for a 9-photo album), then summed across posts. Reads the current-snapshot
  message table only (never `..._message_edit`). No parsing — reads the stored array, not text.
- **No new GRANT.** Collector-owned in `public`; the panel's read-only role sees it via the existing
  SELECT default privileges. Idempotent (`CREATE OR REPLACE VIEW`).

## 2026-09-17 — Panel backend: close live WebSockets on shutdown so the stop stays graceful

`tgagent-web` was being SIGABRT'd (core dump) on every stop: on SIGTERM it logged `service stopping`
then hung for the full `TimeoutStopSec=30`, and systemd force-killed it. Cause: the `/api/ws`
heartbeat handlers park in `async for msg in ws` for the life of the connection, and nothing closed
them on shutdown — so aiohttp's `AppRunner.cleanup()` waited out its `shutdown_timeout` (default
**60s**, longer than the 30s stop budget) for handlers that never returned. The unit's own comment
already promised a "graceful drain (WS clients + pool close)"; the WS-close step was simply never
implemented.

Fix (backend only, no config/unit change):
- **`Hub.close_all()`** closes every tracked socket and empties the hub (guarded per-client, like
  `broadcast`'s drop-on-failure).
- **`build_app` registers it on `app.on_shutdown`.** aiohttp fires `on_shutdown` *before* the runner
  waits out `shutdown_timeout`, so closing the sockets there unblocks the parked handlers and the
  drain finishes at once.
- **`WebServer` caps the runner's `shutdown_timeout` at 10s** (belt-and-suspenders): even a
  non-WebSocket straggler now drains well inside `TimeoutStopSec` (10s cap + the 5s pool-close cap
  < 30s). See `docs/WEB-ADMIN.md`.

## 2026-09-17 — XLSX export presentation: newest-first, no filter/freeze, zone-free date headers

The shared export layer (`src/tgagent/export.py`, feeding both the CLI and the web panel) changed its
spreadsheet presentation (owner directive). Behaviour, not columns:

- **Rows sorted by posting date descending (newest first).** `collapse_posts` now sorts after
  `_link_notes` (linking still needs the chronological input both callers deliver). The sort is
  **stable**, so a video note and its equal-timestamp caption keep their adjacency with the note
  first — the note↔caption pairing survives the reordering.
- **No auto-filter, no frozen header row.** `write_xlsx` no longer sets `ws.auto_filter` or
  `ws.freeze_panes`.
- **Date headers carry no zone suffix.** `Date (MSK)`/`Edited (MSK)` → `Date`/`Edited`. The **values
  are unchanged** — still Moscow-local (`_to_msk`); only the header text dropped the `(MSK)` tag.
- Column set, native cell types, and the CLI/web parity are otherwise unchanged. The frontend
  downloads the binary workbook and does not read header names, so nothing in `web/front` is affected.

## 2026-09-17 — Hashtags extracted at ingest from all of a post's text, stored on the message tables (supersedes the query-time extraction below)

Hashtags are now **extracted at ingest and persisted**, instead of being re-derived downstream at
query time. The collector extracts them at polling time (`src/tgagent/messages.py`: `hashtags`) and
stores them in a new `hashtags text[]` column on `fonbet_channels_monitor_message` and
`..._message_edit` (`sql/0005_fonbet_channels_monitor_message_hashtags.sql`).

- **Why.** A text regex re-parsed what the source already parsed and the two implementations diverged
  (the export kept case; the SQL view lowercased). Reading the source is the single, authoritative
  extraction — and, being stored, needs no per-read parsing.
- **Stored as-is from the source.** Original case, leading `#`, in message order, de-duplicated —
  nothing normalized at store time (future views normalize as they need). *(Superseded 2026-09-20:
  a curated rename map now normalizes a handful of source-side typos/variants at store time — see the
  2026-09-20 entry above. Everything else is still stored source-faithful; non-renamed tags keep
  their original case, and case folding stays a read-time concern.)* `NOT NULL DEFAULT '{}'` (as
  `poll_vote.option_indexes`), so a tag-less post is the empty array. A GIN index backs future
  `hashtags @> ARRAY[…]` filters.
- **UTF-16 offsets.** Telegram offsets/lengths count UTF-16 code units, so the slice is done in
  UTF-16 space — a naive Python-string slice breaks when a non-BMP char (emoji) precedes a tag.
- **Hashtags are captured from ALL of a post's text, not just `.message`** (owner directive). The
  `.message` tags come from Telegram's own parse — the `MessageEntityHashtag` entities, which match
  Telegram's exact hashtag rules (an all-digit `#123` is not a tag) that a regex would not. The texts
  that live OUTSIDE `.message` and carry no such entities — a poll's question/options, an Instant-View
  article body (the same fallbacks `content_text` surfaces) — are scanned by `hashtags_by_regex`, the
  retired export's `(?<!\w)#(\w+)` pattern applied to exactly those texts. Results merge (entities
  first), de-duplicated, `#`/case preserved. So a hashtag anywhere in a poll question or article body
  is now captured, closing the gap this entry originally accepted.
- **One dict-aware extractor, so the live path and the backfill agree.** `messages.hashtags` (and the
  `poll_text` / `rich_message_text` it now calls) read fields off either a live Telethon object or a
  raw `to_dict()` / JSONB mapping (`_field` / `_clsname`), so the collector and the backfill produce
  identical tags from the same message.
- **The two 0004 dashboard views are dropped** by 0005 (query-time extraction retired); new views will
  be built later against the stored column. `docs/DASHBOARD-VIEWS.md` is removed with them.
- **The XLSX export uses the same source extraction** (`src/tgagent/export.py` no longer runs a regex;
  it reads each record's `hashtags`, which the DB export now selects and the CLI gets from `to_row`).
- **Backfill of pre-existing rows runs automatically, once, on the deploy that applies 0005.** The
  migration seeds the column empty; the live self-heal only revisits posts inside the ~30-day re-poll
  horizon, so retired/older posts would stay tag-less forever without a backfill. The install/update
  post-provision hook therefore runs `scripts/backfill_hashtags.py` right after a migration applies
  (`provision_extra._backfill_hashtags`, gated on "a migration was applied this run"). It is
  **best-effort** (a hiccup is logged, never aborts the deploy — new code runs fine against
  not-yet-backfilled rows) and **idempotent** (recomputes from each row's stored `raw` with the same
  extractor; rewrites only rows whose stored array differs), so it is safe to re-run by hand. It
  streams the source rows with a **server-side cursor**, so memory stays bounded on a large history.
  *(Superseded 2026-09-22 — see the 2026-09-22 entry above: the backfill is a **manual** operator step
  only, never run by install/update. `provision_extra` no longer invokes it; a path bug meant it had in
  fact never run automatically. Fill historical/retired rows by running `scripts/backfill_hashtags.py`
  by hand.)*

## 2026-09-17 — First dashboard DB views: per-post (filterable) + hashtag-combination catalogue

> **Superseded 2026-09-17** by the entry above: query-time hashtag extraction and both dashboard
> views were retired in favor of source-extracted, stored hashtags (`sql/0005_*`). Kept for history.

The collector job ships its first **read-only dashboard views** to source the web panel's charts,
tables, and widgets from the DB — `sql/0004_fonbet_channels_monitor_dashboard_views.sql`. The first
requested cut (live state, per calendar month / channel / message type / hashtag → message / view /
reaction / comment counts) is realized as a **per-post base view the consumer filters and
aggregates**, not a pre-exploded per-hashtag rollup.

- **`fonbet_channels_monitor_dash_posts` — one row per logical post.** Carries `month` (Europe/Moscow
  calendar month), `channel_id`/`channel_name`, `msg_type`, a normalized `hashtags text[]`, and the
  metrics. The original month/channel/type breakdown is a plain `GROUP BY` over it; a table widget
  reads the rows directly for drill-down.
- **Hashtags as a filterable set, no double-counting.** Tags are extracted from the (album-combined)
  text at query time, **lowercased + de-duplicated + sorted** into an array. A consumer filters with
  `hashtags @> ARRAY['#a','#b']`: one tag = posts containing it, several = **intersection**, none =
  all posts (untagged posts are the `'{}'` bucket). Because the filter selects each post **once**, a
  multi-tag post is never counted twice — this replaced the earlier "explode one row per single
  hashtag" idea (which double-counts). Per-single-tag charts are still available via
  `unnest(hashtags)`.
- **`fonbet_channels_monitor_dash_hashtag_combos` — combination catalogue.** Every distinct hashtag
  combination present (case/order-insensitive, since the array is already normalized), with totals;
  powers a combination picker and exact per-combination stats. Built on `_dash_posts` (one source of
  truth).
- **Albums collapse to one post (group-MAX), matching `src/tgagent/export.py`.** Members fold by
  `grouped_id`; captions are joined for hashtag extraction. Metrics are the group-max, **not sum**:
  verified against live data, a member's `views` differs across the album (first media most-viewed,
  later less — a 9-photo album observed at 331..390), reactions sit on one member, comments are
  replicated — so max takes the album's real reach/engagement while sum would multiply it by member
  count. (Corrects the export's comment "album parts report the same views"; the *choice* — max — is
  right, the stated reason was not.)
- **Regex mirrors the export under this DB's required `C.utf8` ctype.** PostgreSQL has no lookbehind,
  so `(?<!\w)#(\w+)` becomes `(?:^|[^[:alnum:]_])#([[:alnum:]_]+)`; `[[:alnum:]_]` matches Cyrillic
  here (verified: `#Фонбет`, `#тест2`), and `#a#b`→`#a`, `##tag`→`#tag`, `cat#dog`→nothing, matching
  `export.py`. A `C`/`POSIX` ctype would silently drop non-ASCII tags (see `docs/DATABASE-SETUP.md`).
- **Collector-owned in `public`, panel-readable via existing default privileges** (no extra GRANT;
  docs/DATABASE-SETUP.md). Plain (non-materialized) views, so reads are live. Idempotent via
  `CREATE OR REPLACE VIEW`. (Was documented in `docs/DASHBOARD-VIEWS.md`, removed when the views were
  retired — see the entry above.) The web **endpoint** that queries these was a separate change,
  deferred until the frontend declares its contract in `web/front/FRONTEND.md`.

## 2026-09-17 — Web panel exports a channel's messages as XLSX, from the DB, via a shared module

The panel gains a **channel-message XLSX export**: `GET /api/channels` (picker) and `GET
/api/channels/{channel_id}/export.xlsx?since=&until=`. It reproduces
`scripts/export_channel_posts.py`'s spreadsheet — but **sourced from PostgreSQL**, not Telegram, so
it runs on the DB-only web tier (no telethon, read-only role) without stopping the collector.

- **One implementation, shared.** The album-collapse / video-note-linking / hashtag / MSK / XLSX
  logic moved out of the CLI into **`src/tgagent/export.py`** (telethon-free; openpyxl imported
  lazily). It operates on the normalized `to_row()` record shape, so the CLI (Telethon→records) and
  the panel (DB rows→records) feed the *same* code. The CLI was refactored onto it; the collector
  job is unchanged in behavior.
- **Delivery: direct in-memory response**, built in a worker thread (`asyncio.to_thread`) and
  returned as the response body with `Content-Disposition` — **not** the reserved
  `X-Accel-Redirect`/`/protected/` path. A channel's posts are a few MB; the direct path needs no new
  host dir, no temp-file lifecycle, and no installer change. The reserved X-Accel mechanism stays
  available for a future large/streamed download.
- **Access: any authenticated user (no admin gate).** The endpoints live under `/api/`, so the
  session middleware already gates them; the owner chose to make the export available to every
  signed-in user rather than admin-only.
- **`Channel` leads the columns; native cell types.** A `Channel` name column is prepended (12
  columns). Datetimes are written as real Excel datetimes and counts as real numbers (never
  strings); `write_xlsx` keys formats/widths by header name so the column set can change safely.
- **Sheet name** `Экспорт TG каналов с DD.MM.YYYY` — the `since` filter date (numeric, to fit Excel's
  31-char worksheet-name cap and stay locale-independent). With no `since`, it falls back to the
  collector's monitoring history bound.
- **`BACKFILL_SINCE` relocated to `src/tgagent/monitoring.py`** (telethon-free) so both the collector
  job and the DB-only web tier import the one history-bound constant off `src/` — the job module
  itself pulls in telethon and can't be imported by the panel.
- **openpyxl added to the web tier's deps** (`web/back/pyproject.toml`) — pure-Python, no telethon,
  so the isolation invariant holds.
- **FRONTEND.md export contract rewritten** to this shape (per-channel by id, in the Dashboard
  section, binary download), replacing the earlier `/api/export.xlsx?channel=<name>` all-channels
  draft; the Design-owned frontend (currently on the old draft) is regenerated against it.
- **Review hardening (same change).** Both stages of the export — record collapse *and* workbook
  write — run in the one worker thread (not just openpyxl), so an unbounded export never stalls the
  event loop. Non-transient DB read errors on the two endpoints (missing collector table, missing
  grant) return the **503 §3 envelope** like a transient outage — a **local per-handler catch**, not
  an app-wide middleware, keeping the documented `400/404/503` set unchanged. `channel_id` is bounded
  to int64 (a 400) before it can overflow the bigint codec. `code_paths` now lists `export.py` +
  `monitoring.py` (the newly shared modules).

## 2026-09-16 — Install/update pick the newest qualifying Python for the venv, and say so

The venv is now built from the **newest interpreter on the host that satisfies
`requires-python`**, discovered **dynamically**, with the choice **announced in the install/update
log** — a plug-n-play safety net so an admin who installs a newer Python beside an older distro
default (e.g. `python3` still 3.12, `python3.16` added) gets the service on the new one without
touching anything, and the log says which interpreter and why. Extends the 2026-09-13 "Python
baseline is 3.14+" decision (whose wrappers selected a `>=3.14` interpreter from a **fixed** list
`python3.15 python3.14 python3`, **silently** — so a `python3.16`-only host was *rejected*, and a
switch was invisible).

- **Authoritative selection lives once in `provision.py`** (`select_venv_python` +
  `ensure_venv`), the shared runtime both tiers import off the checkout — the established
  "reuse the runtime, don't copy" pattern. It reads the floor from the service's own
  `requires-python` (single source of truth; `DEFAULT_PYTHON_FLOOR` only as a last-resort
  fallback), enumerates `sys.executable` + every `python3`/`python3.N` on `PATH`, probes each
  one's real version, and picks the highest that qualifies (the running interpreter wins an exact
  tie, so a healthy default is never swapped for an equal-version sibling). The picker is a pure
  function with injectable discovery/probe, unit-tested without real interpreters.
- **Existing venvs are conservative (owner's call).** A healthy venv that still meets the floor is
  **left on its interpreter** — no chasing newer minors, so `update` stays idempotent and doesn't
  churn/rebuild a working environment. A venv is rebuilt (`python -m venv --clear`) **only** when
  its interpreter has gone missing/unusable or dropped below the floor. New minors are adopted
  naturally on the next fresh install/rebuild. (The alternative — always rebuild onto the newest —
  was rejected as needless churn.)
- **The bash wrappers are a minimal bootstrap only.** They exec `install.py` / `update.py` under
  the *first* `python3` / `python3.N` on `PATH` that meets the floor (fail-fast when none does) —
  they do **not** rank interpreters or print a selection notice. `select_venv_python` in
  `provision.py` is the **single authority**: it scans `$PATH`, picks the venv interpreter (which
  may be newer than the bootstrap one), and emits the sole notice. The wrapper restates `3.14`
  only as a bootstrap constraint (rule 8 / CONVENTIONS §2).
- **`python3-venv` tracks the chosen interpreter, and selection is venv-capability–aware.** The
  "cannot create virtualenvs" apt offer names `python3.14-venv` (deadsnakes) for a versioned
  interpreter, `python3-venv` for the bare one, and verifies support against the interpreter that
  will actually build the venv. Selection **prefers an interpreter that already ships
  `venv`/`ensurepip`**, falling back to the newest qualifying one (and the apt offer) only when
  none is ready — so a newer Python missing its `-venv` package never shuts out an older, ready
  one.

Covered by `tests/test_provision_pyselect.py` (floor parsing incl. `==` / `>`; selection across
default-newest / default-too-old / newer-supersedes / venv-capability fallback / nothing-qualifies
/ dedup; the venv build/reuse/rebuild policy incl. the restart-on-rebuild mark; the apt-package
mapping).

**Refined 2026-09-17 (post-`/code-review`).** A max-effort review of the still-uncommitted change
drove: selection is **venv-capability–aware with a fallback** (above); it is **deferred until a
rebuild is actually needed** (a healthy venv is reused without paying for a `$PATH` scan); a
**rebuild records a change** so `update` restarts onto the new interpreter (previously a
venv-only rebuild could skip the restart); a **`--dry-run` never prompts, runs apt, or aborts**
(the venv-support check warns instead); the **bash wrappers were reduced to the minimal bootstrap**
so selection/notice live in `provision.py` alone (removing a false "(< floor)" notice and the
`major == 3` / first-stdout-line / PATH-shadowing scan bugs); the running interpreter's version is
taken from `sys.version_info` rather than a subprocess probe (a transient timeout no longer drops
the qualifying default and forces a spurious switch); and the `requires-python` floor parser
tolerates a malformed (non-string) value and reads `==` / `>` clauses.

## 2026-09-16 — Fonbet monitor: channels are table-driven, added by the admin tool (multi-channel)

The `fonbet_channels_monitor` job now watches **several** channels, and its channel set lives in its
**own** table `fonbet_channels_monitor_channel`: a row's mere **presence** means "monitored" (no flag
column, no separate control table). `poll()` reads that table fresh each tick
(`_LIST_MONITORED_CHANNELS`), so a channel added while the service runs is picked up within one poll
interval — and a removed row stops being polled — without a restart. The hardcoded `CHANNELS` tuple
was retired; there is **no seed** — a fresh DB starts empty and the operator adds the first channel
with the tool, while the existing production DB already carries the original channel's row (the job
upserts it every tick).

This does **not** change the job registry: `fonbet_channels_monitor` is still the one code-registered
job (`jobs/registry.py`), and per-job **cadence/schedules stay code constants**. The 2026-09-14 "code
registry, no config/DB *job* table" decision governs *which jobs exist* and is untouched; what moved
into the DB is one job's channel set — its own runtime data, like its cursors and messages.

Channels are added by `scripts/find_channel_id.py`: after finding a channel by title it verifies, via
`telegram_read.account_is_admin` (high-level `get_permissions`, **no** new raw `tl.functions` call),
that the logged-in account is an **admin or creator**, then prompts the operator `[y/N]` and, on yes,
upserts the row through the job's shared `upsert_channel` — so the tool and the collector write the
identical row and never diverge. The tool now **writes** to PostgreSQL (only after a `y`); the
"stop the service first" rule still applies.

A newly-added channel **cold-starts** through the existing backfill path: no cursor ⇒ `_ingest_new`
scans full history oldest-first, storing posts on/after `BACKFILL_SINCE` (old ones seeded retired),
then `_SET_CURSOR` bootstraps the cursor. `BACKFILL_SINCE` is now anchored to **Moscow time (UTC+3,
no DST)** — local midnight 2026-01-01 (== 2025-12-31 21:00 UTC). The first ingest is uncapped and runs
sequentially with the other channels (acceptable for the operator's admin channels; a per-tick ingest
cap is possible future work).

## 2026-09-16 — Web tier version sourced via a `setup.py` shim (build fix)

`web-install` aborted building the `tgagent-web` wheel: the web backend declared its
version as `[tool.setuptools.dynamic] version = { file = "../../VERSION" }` (the shared
repo-root `VERSION`, two levels above the `web/back` project root), and setuptools'
`config.expand._assert_local` **refuses any dynamic-version `file =` outside the project
root** — a hard guard with no opt-out, independent of the file existing (it does; the build
is in-tree). The collector is unaffected: its `VERSION` sits beside its own `pyproject.toml`.

**Fix:** drop the `[tool.setuptools.dynamic]` block and supply the version imperatively from
a minimal `web/back/setup.py` that reads the nearest `VERSION` walking up from itself — the
same walk-up the runtime uses (`tgagent.runtime.version._find_version_file`). `dynamic =
["version"]` stays in `[project]`; a plain `Path.read_text()` in `setup.py` is not subject to
the out-of-tree guard. Still one source of truth (rule 8) — nothing is restated, no
per-package `VERSION` is committed, and all other metadata stays declarative in
`pyproject.toml`. The runtime already reads `VERSION` independently, so the wheel's baked-in
version is cosmetic (`pip show`).

## 2026-09-15 — Web-admin panel: a second, isolated tier in the same repo (features #1–#3)

Added a **web-admin panel** — an aiohttp backend + a frameworkless static frontend — under a new
`web/` subtree, to observe the collected data. It runs on a **different host** (the DB host) from
the collector. Owner-directed shape and decisions:

- **One product, two deployables (amends rule 3).** The repo now ships two independently
  installable services that share one root `VERSION`, one provisioning engine, and one database —
  **not** `jobsearcher`'s rejected multi-service monorepo (no per-service generator, no
  contract-services). The collector stays the repo root; the panel lives beside it under `web/`.
- **Hard install/run isolation (new binding invariant).** The two installers never provision each
  other: each keys every host object off its own `service` name (`tgagent` vs `tgagent-web`) and
  reads only files under its own `service_root`. `web-install` installs **no** telethon and never
  creates the collector's user/unit/venv/migrations; the collector's `install` never sees `web/`.
  The collector *source* rides along inert in the web host's checkout (never installed, never
  imported beyond the shared telethon-free runtime, never run) — install/run isolation, confirmed
  sufficient by the owner (no sparse-checkout).
- **Reuse the runtime by import, not copy.** The backend is a second `runtime.app.Service` and
  imports `tgagent.runtime.*` + `tgagent.db` off the checkout's `src/` (telethon-free, lazy
  asyncpg); the venv installs only aiohttp + asyncpg + `tgagent_web`. The unit sets
  `PYTHONPATH=/opt/tgagent-web/src`. **Two additive, backward-compatible shared-code changes:**
  `provision.py` now distinguishes `repo_root` (the checkout — git + the checkout-location guard)
  from `service_root` (a subdir, `web/back`); and `db.connect_kwargs` grows optional
  `user` / `password_kind` overrides so a second role reuses the `[postgres]` block.
- **Config/secrets in the shared `/etc/tgagent/`** (files `tgagent-web.*`), not a new dir — the
  runtime's `build_context` already reads that dir, so no runtime change. Per-host isolation means
  only web files land there on the web host.
- **Two DB credentials, both prompted at web-install** (owner directive): the runtime connects as
  a **read-only `tgagent-web`** role; **web migrations** connect as the **`tgagent` owner** (no web
  tables ship yet, so migrations are a wired no-op). Both a host prerequisite; the link is
  **loopback `127.0.0.1:5432`, TLS off** (same host as the DB, so traffic never leaves the box).
- **Auth is a secret file, scrypt-hashed.** Panel users live in the `web-users` secret
  (`login:salt:hash`), not the DB; sessions are stdlib **HMAC-signed cookies** keyed by a
  **generated** `session-key` secret (no aiohttp-session dependency). First user prompted at
  install; managed by `python -m tgagent_web.useradd` / `.passwd` (root, under the venv). Login is
  per-IP rate-limited.
- **nginx fronts it.** The committed site `web/nginx/tgagent.samthesuperhero.ru.conf` is copied to
  `/etc/nginx/conf.d/` by the web post-provision hook (validate + reload on change); it terminates
  TLS for `https://tgagent.samthesuperhero.ru`, serves the SPA from `/var/www/tgagent-web/front`
  (published by the hook; the checkout is `0750`, untraversable by www-data), and proxies `/api/*`
  + `/api/ws` to the loopback backend. An `internal` `/protected/` location + `X-Accel-Redirect`
  is wired now for future file downloads. nginx + the Let's Encrypt cert are host prerequisites.
- **Feature #3 heartbeat.** Collector liveness = `max(fonbet_channels_monitor_cursor.last_polled_at)`
  (advances every ~5-min poll; "live" within a configurable 15 min); "DB last updated" and the
  poll time render in **MSK** via `AT TIME ZONE 'Europe/Moscow'`, with the staleness math on the
  **DB clock**. Broadcast over WebSocket every ~10 s; `db_ok` (from the reconnect monitor) is
  surfaced distinctly from `collector_live`. The broadcast hub is the seam a future NOTIFY-driven
  feed reuses.
- **Path-scoped restart (isolation reinforcement).** Because both hosts pull the same `main`,
  `web-install` declares `code_paths` (the web package + unit, the shared runtime it imports, and
  `VERSION`) so `web-update` restarts the panel only when a pull touches them. `VERSION` is in the
  set so a restart refreshes `/version`+`git_sha`; since rule 8 bumps the shared `VERSION` on every
  code commit, a collector *code* commit restarts the panel too (a brief graceful restart), and only
  a docs-/test-only commit (no bump) reconciles without one. The collector stays conservative
  (restarts on any pull) to never ship stale code.

Covered by `web/back/tests/` (scrypt store, signed cookies, rate limiter, heartbeat shaping +
`DBUnavailable`, the broadcast hub, and the HTTP surface via aiohttp's test client) and root
`tests/test_provision_codepaths.py` (the path-scoped restart signal). Deferred to later features:
web-owned tables (a `webadmin` schema), the NOTIFY-driven live message feed, and downloads.

## 2026-09-15 — DB resilience: code-review hardening

A `/code-review` of the still-uncommitted DB-resilience change (the entry below) surfaced correctness
and robustness defects, fixed together within the same unreleased change. The dominant one was a
**silent data-loss path the change itself introduced**:

- **A command timeout can no longer retire a live poll.** The new `command_timeout` makes a slow
  vote query raise `asyncio.TimeoutError` inside `_sample_poll_votes`; it was neither a recognized
  "poll is gone" miss nor a `DBUnavailable`, so the vote pass counted it as a per-poll **miss** and,
  after `_MAX_REFRESH_MISSES`, set `next_vote_refresh_at = NULL` — permanently retiring a still-live
  poll's vote tracking (and re-emitting the very ERROR tracebacks the change set out to remove).
- **One transient predicate, shared.** `db.is_db_unavailable(exc)` now decides what "briefly
  unavailable → skip the pass" means — `OSError` (incl. `TimeoutError`), plus asyncpg's transient
  errors matched by SQLSTATE class (08/53/57) or client-side class name (`InterfaceError`), so the
  module and its tests still import no driver. `acquire` and `create_pool` both use it. This closes
  the earlier **OSError-only** gap: a non-`OSError` transient (a managed DB restarting, `57P03`; too
  many connections, `53300`) was neither retried nor converted and still crashed the tick with the
  40-line traceback the change meant to eliminate.
- **`acquire` normalizes a mid-query stall.** A transient failure *during* a query (a command
  timeout, a dropped connection) is now re-raised as `DBUnavailable`, so a best-effort call site
  treats it as an abandoned pass, not a per-item error — the actual fix for the retire bug above. A
  non-transient body error (a constraint violation, a Telegram error) still propagates unchanged.
- **`DBUnavailable` is now a `BaseException`.** Like `CancelledError` it is control flow, not an
  application error, so the best-effort `except Exception` guards never swallow it and the four
  `except DBUnavailable: raise` shields are gone — a whole-DB outage always reaches `poll()`, and no
  future acquire site can silently downgrade an outage to a per-item miss.
- **Fail fast, don't multiply.** A connect *timeout* is no longer retried (the stall already spent
  the whole `connect_timeout`; retrying only tripled it back toward the old 60 s hang), while
  fast-failing errors still retry; `pool.acquire()` is given a time budget so waiting for a free slot
  when the pool is exhausted can't hang unbounded. `create_pool` fails fast on a non-transient error
  (a bad password) instead of burning all ten retries on one that can't self-heal.
- **De-duplication.** The tolerate-a-typo config contract (CONTRACTS.md §2) is centralized in
  `Config.getint`/`getfloat` (`tolerant=True`), dropping the copy in `db._timeout` and the
  try/except in the monitor's `_load_schedule_from`.

Supersedes, in the entry below: the "an `OSError`; `TimeoutError` is one" predicate and the
retry-a-timeout behaviour. Covered by a rewritten `tests/test_db.py` (the predicate; fast-fail retry
vs no-retry-on-timeout; a non-transient error surfaced; mid-query normalization vs. a real body
error) and a new monitor test (a command timeout abandons the pass without retiring a live poll).

## 2026-09-15 — Bounded DB timeouts + resilient connection acquisition

Production logs showed the Fonbet monitor failing a poll every few ticks with a `TimeoutError`
raised from `ctx.pool.acquire()`. Root cause: the pool was opening a **new** connection on nearly
every tick, and that connect occasionally stalled to the full 60 s default. Two compounding
factors — (1) the ~300–330 s poll cadence lines up with asyncpg's 300 s
`max_inactive_connection_lifetime`, so the one warm connection is evicted between ticks and each
tick reconnects to the remote DB over the internet; (2) the connect timeout was unbounded (60 s
default) with no per-acquire retry, so a single network blip blocked the worker a full minute and
crashed the tick with a 40-line ERROR traceback. Data impact was mild (the cursor is
`GREATEST`-guarded and re-read each tick; refresh/vote passes are best-effort), so the fix targets
the hang and the noise, not the reconnect itself.

- **Bounded, config-tunable timeouts.** `create_pool` now passes `timeout` (connect) and
  `command_timeout` from `[postgres] connect_timeout` / `command_timeout` (seconds; default
  **15 / 30**), a malformed value falling back to the default (logged), like the job cadence knobs.
- **Reconnect-per-tick kept deliberately.** We did **not** raise `max_inactive_connection_lifetime`
  to hold a connection warm across the 5-minute gap: on a managed remote DB a long-idle TCP can be
  silently dropped by a middlebox, which only trades this connect timeout for a "connection was
  closed" error at query time. A fresh connection each burst is the right pattern for a bursty
  worker on a flaky link.
- **`db.acquire` — a resilient drop-in for `pool.acquire()`.** It retries a transient connection
  failure (an `OSError`; `TimeoutError` is one) a bounded number of times with a short backoff, and
  on exhaustion raises the typed `DBUnavailable`. Only connection *establishment* is retried, never
  the caller's queries. `DBUnavailable` means "abandon this tick": the monitor's best-effort guards
  re-raise it and `poll()` logs it as **one concise WARNING**, not an ERROR traceback — it
  self-heals on the next tick. All ten of the job's acquire sites route through it.

Covered by `tests/test_db.py` (retry/self-heal, `DBUnavailable` on exhaustion, body errors not
retried) and a monitor integration test (a poll skips concisely when the DB is unavailable).

## 2026-09-15 — Poll/vote coverage: code-review hardening

A `/code-review` of the still-uncommitted poll/vote coverage (the entry below) surfaced 15
correctness, robustness, and efficiency defects; fixed together within the same unreleased change.
The dominant cluster was the vote pass inferring state from *absence*:

- **A truncated voter read no longer mass-flips live votes.** `fetch_poll_votes` returns early when
  `stop` is set (a shutdown mid-pagination), which left `_sample_poll_votes`'s `seen` set holding
  only the voters read so far — so every not-yet-read stored voter was computed as a retraction and
  written `is_retracted=true`. Retractions are now inferred (and the poll marked sampled) **only on
  a fully-drained read**; a partial read persists just the votes observed, returns "incomplete", and
  is retried next tick — its schedule is never advanced/retired on the partial snapshot.
- **One poll's sampling error no longer starves the rest.** A non-miss exception used to re-raise
  and abort the whole pass; since `_DUE_POLLS` is soonest-first, the offending poll sat at the head
  and re-raised every tick, so no poll behind it in that channel was ever sampled. Any sampling
  error is now isolated to that poll's miss streak (recognized misses stay quiet, unexpected ones
  are logged), never re-raised.
- **Poll persistence is best-effort and can't strand the critical writes.** `_flush_polls` ran
  ahead of the message-schedule flush in `_refresh_due`'s `finally`, and was not best-effort in
  ingest, so one bad poll — a NULL `option_token` into the NOT NULL column, or the un-arbitrated
  unique token-index collision — could strand ingest's cursor or block the schedule advance and
  thrash the whole due set. Poll flushes are now best-effort everywhere (`_flush_polls_best_effort`),
  a poll recovered on a later refresh tick. A tokenless answer is skipped (it can't be a join key),
  and the `poll_option` token index is now **non-unique** (a per-index upsert can't arbitrate a
  second unique constraint, so a token reassignment would raise instead of upserting).
- **Efficiency, honouring the module's "hold a pooled connection only to flush a batch" invariant.**
  Vote user+vote writes and retractions are now **batched** `unnest` upserts (users, then votes),
  not one round-trip per voter; `poll_writes` and retractions are chunked to `WRITE_BATCH` like the
  message path; the poll aggregate is re-upserted only when first seen or its `total_voters` moved
  (a LEFT JOIN in `_DUE_MESSAGES`), the poll analogue of the message `_snapshot_key` gate; and
  `poll_meta`/`poll_results` are parsed once per poll and threaded into `_store_poll`. (The deferred
  "skip the whole voter re-fetch when total is unchanged" below is a *different*, still-open item.)
- **Two paginator defensive gaps.** A `FloodWaitError` with a zero/absent `seconds` is floored to a
  minimum backoff so a retry can't busy-loop; a `MessagePeerVoteMultiple` with an *empty* `.options`
  list is recognised as multi (→ no options) instead of falling through the truthiness check to the
  single-option path.
- **A test fake that masked a contract; new coverage.** `_DUE_MESSAGES`'s fake returned the full
  stored row (incl. `posted_at`, which the real SELECT omits), so a regression reading a
  not-really-selected column would pass tests yet KeyError in production. The fake now projects
  exactly the real columns (pinned against the SQL), and new tests cover the shutdown truncation,
  per-poll isolation, the unmapped-token skip, the aggregate diff gate, and the two paginator gaps.

## 2026-09-14 — Poll/vote coverage for the Fonbet monitor

Added full poll/vote capture to `fonbet_channels_monitor` (`sql/0003_*`): a user dimension, a poll
dimension (metadata + aggregate results), per-answer options, and per-user votes. Decisions made:

- **First raw `tl.functions` in the repo — deliberate and contained.** Voters are not in the
  history page and there is no high-level client method for them, so `fetch_poll_votes` uses
  `messages.GetPollVotesRequest`, lazily imported and localized to one function
  (`telegram_read._poll_votes_request`) so tests stay telethon-free (they monkeypatch it). This is
  the sole exception to the "high-level calls only" note in `docs/TELETHON-CHANNEL-READS.md`; still
  Telethon 1.x (rule 12), no v2 move.
- **Public polls get voters; anonymous polls get aggregates only.** Telegram exposes individual
  voters *only* for `public_voters` polls. Anonymous polls capture per-option counts + `total_voters`
  (they ride along in the message, refreshed for free by the message pass) and schedule no vote pass.
- **Votes are latest-state only (owner's choice) — no history table.** One row per (poll, user),
  overwritten in place; a `_vote_key` diff skips unchanged rows. A retraction is current state
  (`is_retracted=true`, row kept), detected by re-reading the whole voter set each pass.
- **A separate, poll-specific age-stepped vote cadence.** `_refresh_poll_votes` is an independent
  best-effort pass (mirrors `_refresh_due`: never strands the cursor write) on its own
  `_POLL_SCHEDULE_BUCKETS` / `refresh_poll_*_minutes` knobs, capped at `POLL_REFRESH_DUE_MAX`
  polls/tick, retiring one-final-snapshot on close or past 30 days; a deleted poll is a miss streak.
- **Deferred:** skipping a full voter re-fetch when `results.total_voters` is unchanged (an
  optimization for very large public polls) — not done yet; the per-tick cap + age taper bound cost.

## 2026-09-14 — Age-stepped cadence: code-review hardening

A `/code-review` of the still-uncommitted age-stepped cadence (the entry below) surfaced
correctness and robustness gaps; fixed together within the same unreleased change:

- **A bad per-job knob no longer wedges every channel.** `_load_schedule` runs at the top of
  `poll()`, *outside* the per-channel guard; a non-numeric `refresh_*_minutes` raised `ValueError`
  and — retried forever with the schedule never built — silently halted *all* polling (ingest,
  refresh, liveness) while the unit stayed `active`. It now falls back to the bucket's in-code
  default (logged once), the tolerate-a-typo contract of `getint_list`.
- **The refresh pass can't strand the cursor/liveness write.** `_refresh_due` is now best-effort
  (its error is caught in `_poll_channel`) and flushes accumulated content + schedule in a
  `finally`, so a mid-pass failure advances the schedules already earned and never blocks
  `_SET_CURSOR` — one poison message or flood-wait no longer freezes a single-channel job's cursor.
- **One clock, with jitter, in one round-trip.** `next_refresh_at` is computed in SQL as
  `now() + interval * (0.5 + random())`, not from the worker's clock: the DB clock is authoritative
  (no app/DB skew shifting the cadence) and same-age posts get spread instead of re-forming a
  convoy — the jitter the migration applied but the live path did not. `_flush_schedule` writes the
  whole batch in a single `unnest` UPDATE instead of one round-trip per due post.
- **A transient `None` no longer causes permanent data loss** — see the miss-streak change
  (`refresh_miss_count`) in the entry below.
- **De-duplication & altitude.** The chunked, `None`-aligned fetch-by-id moved to one shared
  `telegram_read.fetch_messages_by_id` (id-keyed, so a short/reordered result can't misassign),
  used by both the job and `inspect_messages.py`; the migration seed dropped its duplicate copy of
  the age ladder (below); `_refresh_due` dropped a redundant `posted_at` fetch; `refresh_count` is
  no longer bumped on a miss (no sample was taken). New tests cover the config fallback, the
  cursor-survives-refresh-failure path, the miss streak, the >`REFRESH_DUE_MAX` cap/ordering, and
  the ON-CONFLICT "schedule not clobbered" invariant (pinned against the SQL text).

## 2026-09-14 — Age-stepped re-poll cadence for the Fonbet monitor

The flat 2-day refresh window (see the hardening entry below) re-read every post ≤2 days old on
every ~5-min tick and **never re-polled anything older** — later edits, forward bumps and
view/reaction growth past 48h were lost. Replaced with a **chronological, age-stepped cadence**:
each collected post carries a `next_refresh_at`; every tick re-polls the posts whose schedule is
due, **by id** (`get_messages`, ≤100/request), at a frequency that declines with the post's age
(`_SCHEDULE_BUCKETS`: 20 min ≤6h, hourly ≤48h, 6h/12h through 7d, daily/weekly through 30d), then
retires it after ~30 days with one final snapshot. The trade is deliberate and not pure gain: the
freshest posts are now sampled *less* often than the flat pass's ~5-min tick, so a rapid edit burst
on a brand-new post can lose intermediate `edited_at` versions between samples (tighten
`refresh_0_6h_minutes` to spend load on that fidelity) — the exchange is the long-tail coverage past
48h the flat pass never had. Decisions within this:

- **Refresh latest only** — no metric time-series table. `_message` keeps the latest snapshot as
  before; only *when/which* posts are re-fetched changed, plus per-message scheduling state
  (`sql/0002_*`: `next_refresh_at`/`last_refreshed_at`/`refresh_count`; retired ≡ `NULL`).
- **By id, not a window walk** — a taper reaching weeks can't be a contiguous newest→oldest scan
  (it would re-read the untouched middle); `get_messages(ids=…)` fetches exactly the due posts.
  First use of `get_messages` in the running service (previously only in `scripts/`).
- **Boundaries in code, frequencies host-tunable** — age boundaries are hardcoded; each bucket's
  frequency is read from the new `[job:fonbet_channels_monitor]` config section (in-code default),
  the first use of the `[job:<name>]` escape hatch (CONTRACTS.md §2).
- **Age from `posted_at`, one owner of the cadence** — ingest seeds each post's `next_refresh_at`
  from its age, seeding aged-out (>30 d) history retired at once, so a months-long first-run
  backfill never stampedes the refresh pass; a per-tick cap (`REFRESH_DUE_MAX`) bounds the rest.
  The age→interval step function lives *only* in the job (`_SCHEDULE_BUCKETS`); the absolute time is
  computed in SQL (`now() + interval * jitter`) so the DB clock is authoritative and same-age posts
  don't synchronize. The one-time `sql/0002` seed encodes only the 30-day retirement horizon and
  marks pre-0002 rows "due soon", letting the first refresh recompute the real cadence — no second
  copy of the ladder in SQL.
- **Deletions retire after a miss streak, not on the first `None`** — `get_messages` returns `None`
  for a removed id, but also for a transient/partial result, so a single `None` no longer retires a
  post (that would permanently freeze a still-live one). The id is retried; only
  `_MAX_REFRESH_MISSES` consecutive misses retire it (last snapshot kept), tracked by a new
  `refresh_miss_count` column. A successful sample resets the streak and — unlike a miss — counts
  toward `refresh_count`/`last_refreshed_at`.

## 2026-09-14 — Job-platform & Fonbet-monitor hardening (code review)

A review of the new job platform surfaced correctness/robustness gaps; fixed together:

- **Edit/metric capture is a *time* window, not a fixed count.** `_refresh_recent` re-scanned
  the newest 50 posts; on an active channel 50 posts is a few hours, so an edit or reaction on a
  post that had scrolled past that window was lost forever. Now it re-scans posts newer than
  `REFRESH_WINDOW` (2 days), capped at `REFRESH_MAX`, and **skips rewriting a row whose volatile
  fields (edit time, views, forwards, reactions, comments) are unchanged** — so a wider window
  costs reads, not writes. *(Superseded by the age-stepped re-poll cadence entry above:
  `_refresh_recent`/`REFRESH_WINDOW`/`REFRESH_MAX` are gone; the skip-unchanged diff survives in
  `_refresh_due`.)*
- **The cursor advances every poll.** `_SET_CURSOR` ran only when new messages arrived, so
  `last_polled_at` froze on a quiet channel and a channel with *no* posts since `BACKFILL_SINCE`
  never got a cursor row → it re-ran the full history scan every tick forever. Now the cursor
  advances over **every post seen** (even pre-backfill history we skip) and is written every poll;
  the `BACKFILL_SINCE` date filter is applied always (a no-op once incremental, since ids are
  monotonic in time), which also makes an interrupted first-run backfill resumable. The
  `offset_date` optimization was dropped for the date filter alone (one mechanism; first run is a
  one-time full scan).
- **Per-channel isolation.** A channel's poll error is caught inside the loop, so one channel's
  transient failure no longer skips the rest that tick.
- **Pool connections are held per write-batch, never across a Telegram round-trip** — a backfill
  no longer pins one of the 5 pool connections idle on network I/O while other jobs starve.
- **Shutdown teardown is bounded and isolated** (`JobManager.stop`): `pool.close()` is time-bounded
  with a `terminate()` fallback, and the client is **always** disconnected even if the pool close
  fails/hangs (an undisconnected client leaks the session — the `AUTH_KEY_DUPLICATED` hazard
  `start()` already guards). Budget re-accounted under `TimeoutStopSec=30` (20 + 4 + 4).
- **Supervisor backoff resets after a healthy run** (`_BACKOFF_RESET_AFTER`), so the restart delay
  tracks *recent* crash frequency instead of growing forever across unrelated failures.
- **Coverage:** `JobManager.start()` (build/auth-gate/pool/cleanup) and `TgAgent.start()` now have
  hermetic tests with faked drivers; the extractor contract regained its degrade-to-`''` cases.

## 2026-09-14 — In-process job platform (one process, one client, many jobs)

tgagent must run several long-running routines concurrently. Decided: an **in-process job
platform**, not separate OS/systemd services per job. A `JobManager` (`src/tgagent/jobs/`)
launches each job as its own asyncio task on the one event loop, sharing a single Telethon
client and a single asyncpg pool, and restarts a crashed job with capped backoff so one failure
never kills the process. Two hard constraints forced one process: **rule 3** (tgagent is one
standalone service — `jobsearcher`'s multi-service machinery is not inherited) and Telegram's
**`AUTH_KEY_DUPLICATED`** (one session = one live connection; a second connecting process logs
the account out — the same hazard the `scripts/` "stop the service first" rule guards). Polling
jobs coexist with future event-driven jobs on the loop; the invariant is never block it.

## 2026-09-14 — Jobs are a code registry with per-job cadence (no config/DB job table)

A job is a **code entity**, not a config/DB row: enabled jobs are listed in
`jobs/registry.py::build_jobs`, and each job owns its targets and polling cadence as constants
in its **own** module (`PollingJob.next_delay()`) — there is no shared scheduler or `[tracking]`
config. Adding/retuning a job is a code change + version bump + redeploy, by design. Chosen over
a config- or DB-driven registry because each channel needs bespoke logic; the `[tracking] sources`
config stub (never read) was retired. First job: `fonbet_channels_monitor` (polling, marked id
`-1001598206949`), which backfills from a start date on first run then tracks incrementally.

**Update (2026-09-16):** still holds for the **job registry** and **per-job cadence**. One
refinement, for `fonbet_channels_monitor` only: its **channel set** is no longer a code constant but
the rows of its own `fonbet_channels_monitor_channel` table (added by the admin tool). The registry,
and cadence-in-code, are unchanged — see the 2026-09-16 entry above.

## 2026-09-14 — Storage is per-job and name-prefixed; extractors are shared

Each job owns a **bespoke storage layer** — its own tables (and any views/triggers), all
**name-prefixed with the job name** (`fonbet_channels_monitor_channel` / `_message` /
`_message_edit` / `_cursor`); jobs never share tables, and a job ships its schema as
`sql/NNNN_<job_name>.sql`. Message tables keep **normalized core columns + a raw JSONB blob**
(full fidelity for fields not normalized yet) plus an edit-version table. The read-side message
*normalization* (type/text/reactions/comments/permalink) and channel-id resolution are **not**
per-job — they were lifted out of `scripts/export_channel_posts.py` into shared, telethon-free
`src/tgagent/messages.py` and `telegram_read.py`, so the jobs and the admin tools agree on
"what is a post's type/text?" rather than forking copies.

## 2026-09-13 — `update` opts out of git's "dubious ownership" guard

``sudo ./update`` failed on the host with ``fatal: detected dubious ownership in repository at
'/opt/tgagent'`` — the pull did nothing. Cause: ``install`` chowns the checkout to the ``tgagent``
user (rule 9 / §4 — the ``0750`` systemd ``WorkingDirectory`` must be owned by the service that
runs in it), but ``update`` runs as **root**, and git refuses a repo whose worktree is owned by
a different user than the process (CVE-2022-24765). Both git calls were affected: ``git pull``
(visible failure) **and** the ``rev-parse HEAD`` code-change probe — so even a pull that somehow
succeeded would have recorded no ``"code"`` change and skipped the restart.

Fix: ``Provisioner._git_cmd`` wraps every provisioner git call with ``-c
safe.directory=<checkout>``. Chosen over the alternatives because it is scoped to the single
invocation — it edits **no** persistent host config (not root's global gitconfig) and trusts
**only** this checkout (not ``*``). ``-c`` on the command line is honoured; only the repo's own
``.git/config`` is ignored for ``safe.directory``, which is the hole the CVE fix closed.
Not touched: ``runtime/version.py``'s ``git_sha`` runs **as the service user**, which owns the
checkout, so it never hits the mismatch. Regression test reproduces the guard hermetically via
git's ``GIT_TEST_ASSUME_DIFFERENT_OWNER`` hook.

## 2026-09-13 — `inspect_messages.py`: raw-message diagnostic for blank exports

The XLSX export's **Contents** column is blank for some posts. Root cause: Contents is filled
from ``msg.message`` only, so it is empty whenever a post's readable text lives elsewhere. Three
shapes, confirmed by inspecting the raw messages:

- **poll** — carries *no* ``message`` text; the question/options live in ``media.poll``
  (``Poll.question`` / ``PollAnswer.text``, a ``TextWithEntities`` on recent MTProto layers, a
  plain ``str`` on old ones). The exporter never reads them, so every poll exports blank. This
  is the one real gap to fix in the exporter.
- **video_note** (and voice/sticker) — genuinely captionless; blank is correct.
- **"text"** — empty or whitespace-only (spaces / blank lines / NBSP, which
  ``str.strip()`` drops); the exporter's ``if text.strip()`` filter drops it by design.

Added a **third** ad-hoc tool, ``scripts/inspect_messages.py`` (same shape/caveats as the other
two — reuses config/secrets + the export tool's channel resolution and type label): fetch
messages by ``--ids`` and print Telethon's ``.stringify()`` plus a summary (type, ``message``
repr *with length/stripped-length*, poll question/options, forward/action/markup/entity flags).
It is the standing way to tell the three shapes apart on a live channel. Fixing the exporter's
poll gap (surfacing the question/options) is proposed but **not yet applied**.

## 2026-09-13 — install/update refuse a checkout that is not `/opt/tgagent`

The checkout **must be `/opt/tgagent`** (§4, rule 9): that path is the systemd
`WorkingDirectory`, and it is where the ad-hoc `scripts/` and the `install`/`update` wrappers
live. But `ensure_venv` builds the venv at `/opt/tgagent/.venv` and `pip install`s *this*
checkout's package into it from wherever the script runs — so cloning elsewhere and running
`sudo ./install` from there produced a **working service** whose `/opt/tgagent` held nothing
but `.venv`. It surfaced on the host as `/opt/tgagent/scripts/find_channel_id.py: No such
file`, and left `sudo ./update` pulling a checkout the running service never reads.

- **Root cause was documentation + a missing guard**, not the provisioner's path logic. The
  README quickstart (`git clone …; cd tgagent; sudo ./install`) cloned into the current
  directory, contradicting §4. Fixed: the quickstart now clones into `/opt/tgagent`.
- **Guard added** (`Provisioner._check_checkout_location`, run first in `run()`, before
  `git pull`): a real `install`/`update` whose `service_root` ≠ `<opt-root>/<service>` fails
  with an actionable message; a `--dry-run` warns instead, so a dev-checkout preview (never at
  `/opt/tgagent`) still completes. The invariant is checked against whatever `--opt-root`
  resolves to, not a hard-coded `/opt`.

## 2026-09-13 — Ad-hoc admin tools live in `scripts/`, reusing the session

Operator utilities that are run by hand — not the running service, not install/update — live
in a new top-level `scripts/` directory (see `scripts/README.md`), separate from the service
package (`src/tgagent/`) and the root install/update tooling. Shape:

- **They reuse the project's plumbing**, not a parallel one: `runtime.load_config` +
  `SecretLoader` for config/secrets and `telegram.build_client` for the MTProto **user-account**
  client (telethon stays lazy, so importing them needs no telethon). `--config`/`--config-dir`
  override the locations for a dev checkout; a `sys.path` insert lets them run from a bare clone.
- **They reuse the stored `session`** rather than minting their own, so the caveat is
  operational: the same auth key driven by two live connections can trip `AUTH_KEY_DUPLICATED`
  and log the service out. Documented rule — **stop the service while a tool runs**.
- First tool: `find_channel_id.py`, a title→id lookup over the account's dialogs (prints both the
  bare id and the marked `-100…` peer id). It answers "which channel id does the tracker point at?"
  for config and for the post-export tool. *(Was read-only; since 2026-09-16 it can also add an
  admin-of channel to monitoring after a `[y/N]` prompt — see that entry.)*
- Second tool: `export_channel_posts.py`, a read-only export of a channel's posts from a start
  date (default `2026-01-01` UTC) to an **XLSX** — date, id, type, contents, `#hashtags`, views,
  and total likes (the sum of all reaction counts, whatever the emoji). Media albums are
  collapsed to one row (views/likes taken as the group max, so nothing is double-counted).
- **Dependency call — `openpyxl` in the *core* deps, not an optional extra.** The export tool's
  XLSX writer (`openpyxl`) sits in the service's main `dependencies`, so `install`/`update`
  always place it in the venv (`ensure_venv` runs `pip install .[test]` every run) and the tool
  "just runs" — accepting that the tracker service itself never imports it. Alternatives
  considered and rejected: an optional `tools` extra (`update` would not reinstall it, so the
  tool could silently break after an update); a stdlib-only XLSX writer (more error-prone for a
  deliverable opened in Excel). This is a deliberate, owner-approved exception to "keep the
  service's runtime deps lean".

## 2026-09-13 — Code-review hardening of the login/session bootstrap

A `/code-review` of the login feature drove these fixes — behaviour and de-duplication — all
within the still-uncommitted 0.2.0 work:

- **An empty login code can no longer mint a bogus session.** A blank entry is re-asked, never
  passed to `sign_in` (Telethon 1.x treats a falsy code as "resend the code" and returns
  *unauthorised*), and the `StringSession` is serialised only after `is_user_authorized()`
  confirms the sign-in took — so an install can't report success while writing a
  non-empty-but-useless `session` secret that fails auth at every later start.
- **More login failures are actionable, not bare class names:** a wrong `api_id`/api-hash, an
  unregistered or banned phone, and a flood-wait *during sign-in* each get a "fix X and re-run"
  message (with the wait time where Telegram supplies one).
- **`--reset-secret` never destroys a good secret on a run that cannot replace it.** The
  provisioner's secret ladder now obtains the new value **first** and discards the stored one
  only on the branch that goes on to write — so a terminal-less reset refuses with the old value
  intact, and a failed re-mint keeps the existing session.
- **De-duplication:** one secret-provisioning ladder (`Provisioner._provision_secret`, shared by
  `ensure_secrets` and the session mint); one `tgagent.runtime.terminal` for the `isatty` and
  echo-off-`getpass` guards (previously copied in `provision.py` and `login.py`); a
  `Provisioner.venv_python` accessor; and `SESSION_MARKER` imported from its one source,
  `tgagent.login`, rather than hand-synced.

## 2026-09-13 — Telethon session minted by an install-time interactive login

The `session` secret is **minted**, not asked-for like `api-hash`/`db-password`: its value does
not exist until a human completes a Telegram **user-account** login (MTProto application API —
phone → one-time code → optional 2FA; **never the Bot API**, no bot token). `install`/`update`
run it via the tgagent-specific post-provision hook (`provision_extra._mint_session` → `python
-m tgagent.login` under the venv). Shape:

- **Value minted in the venv, written by the root provisioner.** `telethon` lives in the venv,
  so the login runs there and prints the `StringSession` on stdout (one `TGAGENT_SESSION:` line;
  every prompt on stderr; refuses a direct terminal run so the session never lands in
  scrollback). The stdlib/root hook captures it and writes it with the provisioner's atomic
  `0400`/owner/idempotency discipline — one audited secret-write path, reused. (Alternative
  considered: the login writing the file itself — rejected to avoid duplicating that discipline.)
- **Idempotent via the shared ladder**: `_mint_session` runs `Provisioner._provision_secret` —
  the same present-non-empty → skip; empty/`--reset-secret session` → (re)mint; missing + no
  terminal → clear failure; atomic-`0400` logic the asked-for secrets use — passing only its own
  `obtain` (the login) and `change="session"`. `runtime/provision.py` stays generic/stdlib-only
  and gains no Telegram logic.
- A shared `telegram.py` `build_client` (lazy `telethon`) serves both the login and the future
  service. Supersedes the README's "one-time login — command TBD" placeholder; complements the
  "Telethon session stored as a 0400 secret" decision below.

## 2026-09-13 — Foundation inherited from `jobsearcher`

`tgagent` inherits the generic engineering foundation of the sibling `jobsearcher`
project — conventions, the async runtime, and the install/update + systemd deployment
discipline — while leaving behind the job-search domain and the multi-service machinery.
The four shaping decisions (this session):

- **Single standalone service.** The repo root *is* the service; one root `VERSION`. Not
  inherited: the one-directory-per-service monorepo layout, the `new-service` generator,
  and contract-services.
- **INI + secret-files config, not `.env`.** World-readable `0444` INI at
  `/etc/tgagent/tgagent.ini`; owner-only `0400` secret files
  `/etc/tgagent/tgagent.<kind>`; env overrides `TGAGENT_<SECTION>__<KEY>`. The prior
  `.env.example` was removed.
- **Full install/update engine.** Port `jobsearcher`'s idempotent `provision.py` engine +
  thin `install.py`/`update.py` + systemd unit (stripped of contract-vendoring and
  RabbitMQ topology).
- **PostgreSQL only.** Raw `asyncpg` + versioned `.sql` migrations (no ORM). **RabbitMQ
  deferred**; its conventions are kept documented for when a queue is needed.

## 2026-09-13 — Python baseline is 3.14+

The service targets **Python 3.14+** (`requires-python = ">=3.14"`, ruff
`target-version = "py314"`). The install/update wrappers select a `>=3.14` interpreter for
the venv. (Supersedes the README's earlier "3.11+".)

## 2026-09-13 — Telethon session stored as a 0400 secret

The Telethon **`StringSession`** is stored as the `session` secret
(`/etc/tgagent/tgagent.session`, mode `0400`), not as a `*.session` file in the working
directory — it fits the inherited secret model and keeps nothing account-granting in a
world-readable place. A one-time interactive login (phone + code) mints it; that bootstrap
is tgagent-specific application code, not inherited runtime.

## 2026-09-13 — No HTTP surface (pure worker)

tgagent runs as a **pure worker**: no HTTP server, no `/health`+`/version`, no `aiohttp`
dependency. The inherited HTTP conventions are recorded as deferred (`CONVENTIONS.md` §9,
`CONTRACTS.md` §4) for if/when a surface is added.

## 2026-09-13 — PostgreSQL reached over TLS on the shared cluster

tgagent uses the **same PostgreSQL cluster** as `jobsearcher`. Its database and login user
are a **host prerequisite** — created outside this repo with a password install only asks
for. The connection uses **TLS with full verification** (certificate + hostname), against
a **Let's Encrypt domain certificate**; the DB listens on an **obfuscated (non-standard)
port**. `ca_cert` stays blank (public CA). Host setup and the MCP access pattern are
documented in [`DATABASE-SETUP.md`](DATABASE-SETUP.md).
