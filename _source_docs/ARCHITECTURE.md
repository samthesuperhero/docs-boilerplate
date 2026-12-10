# Architecture

> **Status:** early / mostly proposed. Describes the single-service architecture of
> `tgagent`. Generic deployment framing is inherited from `jobsearcher`; the tracker
> logic itself is being built.

## What tgagent is

A single Linux service that authenticates to Telegram as a **real user account** over
MTProto (Telethon) and runs several long-running **jobs** concurrently — each watching some
channels/chats on its own cadence — persisting collected messages/edits to PostgreSQL as a
data-collection layer for downstream processing and alerting. It is one process (one systemd
unit): Telegram's `AUTH_KEY_DUPLICATED` allows only one live connection per session, so the
jobs share a single Telethon client rather than running as separate services.

## Components

```
          +--------------- tgagent (systemd, asyncio — ONE event loop) --------------+
          |                                                                          |
 Telegram | telegram.py — ONE shared Telethon user client                            |
 (MTProto)|    ^                                                                     |
   <-----> |    |   service.py -> jobs/manager.py (JobManager) supervises concurrent  |
          |    |   jobs (asyncio tasks), sharing one client + one asyncpg pool:       |
          |    |      • fonbet_channels_monitor  (polling)                            |
          |    |      • public_channels_parser   (event-driven + comments)           |
          |    v                                                                     |
          | messages.py (normalize) --> per-job SQL --> db.py (asyncpg) |<-TLS-> PostgreSQL
          | config (INI) + secrets (0400): api-hash, db-password, session            |
          +--------------------------------------------------------------------------+
```

- **`telegram.py`** — the shared Telethon **user-account** client builder
  (`build_client`), used by both the login tool and the running service. Connects over
  MTProto (the **application API**, not the Bot API) using `api_id` (config), `api-hash`
  (secret), and — for the service — the `session` `StringSession` (secret). `telethon` is
  imported lazily so the module (and the tests) load without it.
- **`login.py`** — the one-time interactive login, run under the venv as
  `python -m tgagent.login`. Drives the phone → one-time code → optional 2FA flow by hand
  (never `client.start()`), mints the `StringSession`, and prints it on stdout for the
  installer to capture. Invoked by `install`/`update` via the post-provision hook
  (`provision_extra._mint_session`), which writes the value to the `session` secret with the
  provisioner's atomic-`0400` discipline; re-mint with `sudo ./install --reset-secret session`.
- **`service.py`** — the `runtime.app.Service`: on `start()` it builds the `JobManager` over
  the code registry of jobs and starts it; on `shutdown()` it stops the manager (graceful).
- **`jobs/`** — the job platform. `manager.py` (`JobManager`) opens the one shared client +
  pool and supervises each job as its own task, restarting a crashed job with backoff so one
  failure never takes down the process. `base.py` defines `Job` and `PollingJob` (a job owns
  its own cadence via `next_delay()`); `registry.py` (`build_jobs`) is the **code registry**
  of enabled jobs. `fonbet_channels_monitor.py` is the first job — a **polling** monitor of
  channels the account administers (see below). `public_channels_parser.py` is the second — an
  **event-driven** parser of PUBLIC channels the account only subscribes to: it registers Telethon
  `NewMessage`/`MessageEdited` handlers for the channels **and their linked discussion groups**
  (capturing comments + comment edits), excludes the admin-only `views` stat, takes a per-channel
  `parse_since` floor, recovers an offline gap by a cursor-based reconciliation scan on
  (re)connect (not a poll timer — a `StringSession` keeps no update state across a restart), and
  runs human-triggered reparse/add/backfill work the admin CLI (`scripts/public_channels.py`)
  enqueues into a DB command queue (`sql/0012`) that this live collector drains via LISTEN/NOTIFY.
  See §Concurrency and `docs/TELETHON-CHANNEL-READS.md`.
  `descriptors.py` is a second, **telethon-free** registry alongside `registry.py`: frozen
  `JobDescriptor`s (name, display label, SQL `table_prefix`, and the per-job web nav `sections`)
  that the **web-admin tier** imports off `src/` to drive its job selector and scope its reads —
  the seam that keeps "jobs are code" while letting the DB-only panel enumerate jobs without
  importing a collection module. `build_jobs` asserts the two registries stay in sync (every
  runnable job has a matching descriptor), so adding a job without a web descriptor fails fast.
- **`messages.py`** — telethon-free extractors that normalize a message (type, text, reactions,
  comments, permalink) into row columns + a raw-JSON blob; shared by jobs and the admin tools.
- **`telegram_read.py`** — resolve a channel by its marked/bare id via the account's dialogs.
- **`db.py`** — an `asyncpg` connection pool and hand-written SQL; schema lives in
  versioned `sql/NNNN_*.sql` migrations applied by `dbmigration.py`. **Storage is per-job:**
  each job owns bespoke tables (and any views/triggers), all name-prefixed with the job name
  (e.g. `fonbet_channels_monitor_*`); jobs never share tables. A job may also ship read-only
  **dashboard views** for the web panel (name-prefixed, in `public`, read via the panel role's
  SELECT default privileges). Message rows carry a source-extracted `hashtags text[]` at ingest (the
  `.message` tags from Telegram's `MessageEntityHashtag` entities, plus any in a poll's
  question/options or an Instant-View article body), then **normalized via a curated rename map**
  (typo/variant fixes, singular→plural merges) before storage; existing rows are re-normalized by
  `scripts/rename_hashtags.py` (see `docs/DECISIONS.md`).
- **`runtime/`** — inherited generic runtime (config/secrets/logging/runner/provision);
  see `CONVENTIONS.md` §10.

## Deployment

- Runs as the systemd unit `tgagent.service` under the dedicated OS user `tgagent`
  (`CONVENTIONS.md` §5). Logs to journald.
- Provisioned by idempotent `install.py` / `update.py` (`CONVENTIONS.md` §3). Config and
  secrets live in the shared `/etc/tgagent/` (`§4`).
- **PostgreSQL** is a host prerequisite on the shared cluster, reached over TLS with full
  verification (`DATABASE-SETUP.md`).

## Web admin panel (separate tier, separate host)

A read-only **web-admin panel** (`web/`, service `tgagent-web`) runs on the **DB host** — a
different machine from this collector — to observe the collected data. It is a second aiohttp
`runtime.app.Service` (HTTP + WebSocket) plus a frameworkless static frontend behind **nginx**,
installed and run in **isolation** from the collector (`web/web-install`; neither installer
provisions the other, and telethon is never installed on the panel host). The two tiers integrate
**only through the database**: the panel connects **read-only** over loopback, infers collector
liveness from `max(<prefix>_cursor.last_polled_at)` (e.g. `fonbet_channels_monitor_cursor`), and
pushes a heartbeat (collector-live + DB-last-updated in MSK) to the browser over WebSocket. It is
**job-aware**: a selector (served by `GET /api/jobs` from the shared `jobs.descriptors` registry)
drives the nav and an optional `?job=` scopes each read to that job's name-prefixed tables — including
the heartbeat, which the WebSocket hub fans out **per job** so each client sees only its job's
liveness. It reuses this project's
telethon-free `runtime` + `db` + `jobs.descriptors` modules off the checkout `src/`. Full detail:
[`WEB-ADMIN.md`](WEB-ADMIN.md).

## Concurrency model

All jobs are coroutines on **one** asyncio event loop — the loop is the scheduler. The
`JobManager` launches each job with `asyncio.create_task` and they interleave at every `await`,
sharing the one Telethon client (Telethon runs its own receive/update loop on the same loop and
demuxes concurrent requests over the single connection) and the one asyncpg pool. A **polling**
job self-schedules — `poll()` then sleep on a timer that also wakes on `stop` — while a future
**event-driven** job registers Telethon handlers and awaits `stop`, its handlers fired by the
update loop. The one invariant: **never block the loop** — all I/O is async (asyncpg ✓) and any
CPU-heavy work goes to `run_in_executor`, otherwise one job would stall every other job and
Telethon's update reception. The jobs also share the account's flood-limit budget, which is why
cadence is chosen per job in code (a job may expose specific knobs — e.g. its re-poll
frequencies — in a `[job:<name>]` config section for host tuning).

## Data flow (happy path)

1. Service starts → loads config + secrets → `JobManager` connects the one Telethon client with
   the stored session → opens the one asyncpg pool → launches one supervised task per job.
2. Each polling job, per watched channel (a per-channel failure is isolated — logged, and the
   other channels still get polled): reads its cursor, catches up new posts via `iter_messages`
   (or backfills from a start date on first run), **re-polls the posts whose age-stepped schedule
   is due** — fetched by id (`get_messages`) at a cadence that declines with each post's age and
   stops after ~30 days — to pick up edits/reactions/views on posts already collected, and advances
   its cursor **every** poll — so `last_polled_at` is a true liveness signal and a quiet channel
   never re-backfills. Pooled connections are held only to flush a batch of writes, never across a
   Telegram round-trip.
3. Each message is normalized (`messages.py`) and upserted into that **job's own** tables (latest
   snapshot in `<job>_message`, edit versions in `<job>_message_edit`), raw JSON kept alongside;
   a re-poll rewrites a row only when its volatile fields changed, but always advances that post's
   next-refresh schedule (retiring it after ~30 days — or a post that stays missing across a streak
   of re-poll misses — after the final snapshot). The refresh pass is best-effort: an error there
   is logged and never blocks the cursor/liveness write.
3a. A **poll** post also gets vote coverage on its own age-stepped schedule (a second best-effort
   pass): a **public** poll's full voter list — who voted, for which option(s) — is fetched via
   `messages.getPollVotes` and stored latest-state per (poll, user) in `<job>_poll_vote` (with the
   voter in `<job>_user`), while poll metadata + aggregate results land in `<job>_poll` /
   `<job>_poll_option` for **every** poll (anonymous polls expose no voters, only aggregates). The
   vote pass retires a poll after one final snapshot once it closes or ages out. A retraction is
   inferred only from a **fully-drained** voter read, so a shutdown mid-pagination never mass-flips
   live votes; one poll's sampling error is isolated to that poll and never starves the rest.
4. On SIGTERM/SIGINT: set stop → jobs wake/return → manager cancels stragglers, then closes the
   pool and client — **each step bounded and isolated** so a stuck close can neither overrun
   `TimeoutStopSec` nor stop the client from disconnecting — exit 0.

## Open decisions

- [x] Tracking-source configuration shape — **resolved**: the set of jobs and each job's cadence are
      defined **in code** (the `jobs/registry.py` code registry + each job's own constants), not
      `[tracking]` config. A job's *channel set* may still be data: `fonbet_channels_monitor` reads
      its monitored channels from its own `fonbet_channels_monitor_channel` table (rows added by
      `scripts/find_channel_id.py`, admin-gated + human-confirmed), not a code constant.
- [x] Message/edit storage schema — **resolved**: normalized core columns + raw JSONB, an
      edit-version table, and a per-job cursor; **per-job, name-prefixed** (`sql/0001_fonbet_channels_monitor.sql`).
- [x] The one-time login/bootstrap command that mints the `session` secret — **done**:
      `tgagent.login`, run by install via the post-provision hook (see Components above).
- [x] Backfill vs live-only tracking — **resolved** (per job): the first job backfills from a
      start date on an empty cursor, then tracks incrementally; history depth is a job constant.
- [x] Re-poll cadence for already-collected posts — **resolved** (per job): an age-stepped
      schedule stored per message (`next_refresh_at`), re-polled **by id** at a frequency that
      declines with post age and retires after ~30 days; boundaries in code, frequencies
      host-tunable via `[job:<name>]` (`sql/0002_fonbet_channels_monitor_refresh_schedule.sql`).
- [x] Poll/vote capture — **resolved** (per job): public polls get per-user votes via
      `messages.getPollVotes` on a separate age-stepped vote cadence; all polls capture aggregate
      results (`sql/0003_fonbet_channels_monitor_polls.sql`). The one deliberate raw `tl.functions`
      use in the codebase; latest-state votes only.
- [~] Dashboard/analytics views for the web panel — the first cut (`sql/0004_*`, per-post +
      hashtag-combination views with query-time hashtag extraction) was **retired** (`sql/0005_*`) in
      favor of source-extracted, stored hashtags on the message tables (`hashtags text[]`, GIN-indexed;
      see `docs/DECISIONS.md`). Rebuild against that column: `sql/0006_*` adds the per-channel
      single-hashtag view (`fonbet_channels_monitor_dash_channel_hashtag`), and `sql/0007_*` extends it
      with the hashtag-**combination** rollup — single tags, pairs, triples, and an untagged bucket in
      one view, keyed by a sorted `hashtags text[]` + a `tag_count` discriminator. `sql/0008_*` adds a
      **monthly** sibling (`fonbet_channels_monitor_dash_channel_hashtag_monthly`) — the same cut
      bucketed per calendar month at Europe/Moscow boundaries, exposed both as `year`/`month` integers
      and a `month_start` `timestamptz` (first instant of the month). `sql/0009_*` adds the plain
      per-channel per-calendar-month **totals** view (`fonbet_channels_monitor_dash_channel_monthly`) —
      message/view/reaction/comment counts with NO hashtag dimension, so each logical post is counted
      exactly once (the hashtag views' buckets overlap and can't be summed to a per-channel total; this
      one can). Same album-fold + Moscow-month bucketing as 0008.
- [ ] Downstream handoff mechanism (a message queue — deferred; see `CONVENTIONS.md` §9).
