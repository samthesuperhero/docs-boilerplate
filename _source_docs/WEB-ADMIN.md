# Web-admin panel (`web/`)

> A read-only web panel to observe the data the collector gathers. It is a **second,
> independently-installed service** (`tgagent-web`) that lives in this repo under `web/` and runs
> on the **DB host** — a different machine from the collector. This doc covers its architecture,
> the strict isolation between the two tiers, host prerequisites, install/update, and the operator
> how-tos (managing panel users). Binding framing is in [`CLAUDE.md`](../CLAUDE.md) rule 3 and the
> decision log in [`DECISIONS.md`](DECISIONS.md).

## What it is

- **Backend** (`web/back`) — an **aiohttp** HTTP + WebSocket service on **Python 3.14+**, built on
  the same generic runtime as the collector (`tgagent.runtime` — config/secrets/logging/signals/
  graceful shutdown) and the same DB helpers (`tgagent.db` — pool, resilient `acquire`,
  `DBUnavailable`). It connects to PostgreSQL **read-only**. It exposes a JSON API + a WebSocket
  and nothing else.
- **Frontend** (`web/front`) — a **frameworkless** single-page app (plain HTML5/CSS/JS, no build
  step, responsive web/tablet/phone). Served as static files by **nginx**.
- **nginx** terminates TLS for `https://tgagent.samthesuperhero.ru`, serves the SPA, and reverse-
  proxies `/api/*` and `/api/ws` to the backend on `127.0.0.1`.

Panel features implemented so far:

1. **Boilerplate + HTTP API + stable DB connection with reconnect monitoring** (`/health`,
   `/version`, a background DB health monitor that self-heals a transient outage).
2. **Login** of panel users against a secret-file credential store (scrypt-hashed), with an
   HMAC-signed session cookie and per-IP login rate limiting.
3. **WebSocket heartbeat** — whether the collector is **live** and the **DB last updated**
   timestamp, in **Moscow time (MSK)**, pushed to the browser in real time. On stop, the service
   **closes every live socket** (`Hub.close_all()`, wired to aiohttp's `on_shutdown`) so the parked
   `/api/ws` handlers unblock and the drain completes well inside `TimeoutStopSec` — without it the
   long-lived sockets held the runner cleanup open until the stop timed out and the process was
   aborted. The runner's `shutdown_timeout` is also capped (10s) as a backstop for any other
   in-flight request.

## The two-tier isolation invariant

The collector (`tgagent`) and the panel (`tgagent-web`) are installed and run on **separate
hosts**, and **neither installer provisions the other**. This is structural, not by convention:

| Host object | Collector (`./install`) | Web panel (`./web-install`) |
| --- | --- | --- |
| OS user | `tgagent` | `tgagent-web` |
| Code checkout | `/opt/tgagent` | `/opt/tgagent-web` |
| Virtualenv | telethon, asyncpg, openpyxl | **aiohttp, asyncpg, openpyxl — no telethon** |
| Config + secrets | `/etc/tgagent/tgagent.*` | `/etc/tgagent/tgagent-web.*` |
| Data | `/var/lib/tgagent` | `/var/lib/tgagent-web` |
| systemd unit | `tgagent.service` | `tgagent-web.service` |
| DB migrations | root `sql/` | `web/back/sql/` (none yet) |
| nginx | — | `/etc/nginx/conf.d/tgagent.samthesuperhero.ru.conf` |

The two tiers integrate **only through the database**. The panel's backend reuses the collector's
telethon-free shared modules by importing them off the checkout's `src/` (the unit sets
`PYTHONPATH=/opt/tgagent-web/src`) — `runtime` + `db` for config/secrets/pool, `export` +
`monitoring` for the XLSX channel export (the same album-collapse/row logic the CLI uses, and the
collector's `BACKFILL_SINCE` history bound), and `jobs.descriptors` for the job selector / per-job
nav + SQL-prefix scoping (see [Multi-job model](#multi-job-model-job-selector)). The collector's
*source* is present on the web host but is **never installed, never imported beyond those shared
modules, never run**, and telethon is never present — importing `jobs.descriptors` pulls in no
telethon (pinned by a test), and it is the only `tgagent.jobs` module the panel touches (the
runnable job modules in `tgagent.jobs.registry` are collector-only). openpyxl **is** in the web venv (pure-Python, no telethon) because the export writes XLSX. Because both hosts pull the same `main`, `web-update` restarts the panel only when a pull
touches its `code_paths` (the web package + unit, the shared modules it imports — runtime, db,
export, monitoring — and `VERSION`).
`VERSION` is in that set so a restart refreshes `/version`+`git_sha`; since rule 8 bumps the shared
`VERSION` on every code commit, a collector code commit restarts the panel too (briefly), while a
docs-/test-only commit reconciles without a restart.

## Multi-job model (job selector)

The collector can run several **jobs**, each a bespoke code module owning **name-prefixed** tables
(`<job>_message`, `<job>_dash_*`, …). "Job" is a **code concept, not data** — there is no `jobs`
table and no `job_id`; the enabled jobs are a code registry (`src/tgagent/jobs/registry.py`). So the
panel learns about jobs from **code**, not a query, and is **job-aware**: a selector drives both the
left nav and which job's data each section reads.

- **The descriptor registry (shared, telethon-free).** `src/tgagent/jobs/descriptors.py` mirrors
  `monitoring.py`: import-light (stdlib only), imported by **both** tiers off the checkout `src/`.
  It holds, per job, a `JobDescriptor(name, label, table_prefix, sections, liveness_column)` where
  `sections` is an ordered list of `SectionDescriptor(view, label, admin)` and `liveness_column` is
  the `<prefix>_cursor` timestamp the heartbeat judges liveness by (`last_polled_at` for a poll-based
  job — the default; `last_event_at` for an event-driven one). It is the **one source of truth** for
  the selector and nav, and — **server-side only** — for each job's SQL `table_prefix` and
  `liveness_column`. The runnable
  jobs (`registry.py`) pull in the collection stack; the descriptors carry only the facts the web
  tier needs, so the panel imports them without touching a telethon-laden module.
- **`GET /api/jobs`** serves the model: `{"jobs":[{name,label,sections:[{view,label,admin}]}],
  "default":"<name>"}`, **filtered to the jobs the signed-in user may access** (see *Per-user job
  access* below). `default` is the first of the user's permitted jobs (`""` when they have none).
  `table_prefix` is **never** sent to the browser (a storage detail); the section `admin` flag is a
  **cosmetic** nav hint — real authorization stays server-side at the data endpoints.
- **The `?job=<name>` param** on the data endpoints (`/api/channels`, the export,
  `/api/dash/*`, and `/api/ws` at handshake) is resolved against the user's **permitted** jobs:
  absent ⇒ the user's default job, a permitted name ⇒ that job. A name that is unknown **or that the
  user may not access** ⇒ `400` — the two are **indistinguishable**, so the panel never reveals that
  a job the user cannot open exists. The resolved descriptor's `table_prefix` — **never the raw
  request value** — is interpolated into the query text the same safe way the MSK-month bound is (all
  user values stay on bind params); `table_prefix` is additionally constrained to `[a-z][a-z0-9_]*`
  at construction, so the interpolation is defence-in-depth over an already-trusted value.
- **Registry/descriptor sync is enforced.** `build_jobs` (collector startup) asserts every
  registered job has a descriptor whose `table_prefix` equals its name, so adding a job without a
  web descriptor fails fast rather than silently leaving it off the panel.

### Per-user job access

Which jobs a panel user may open is **per user**, enforced **server-side** and mirrored in the UI:

- **Storage.** Each `web-users` record carries an optional fourth field — the comma-separated set of
  job names the user may access (`login:salt:hash:job1,job2`). A four-field record with an empty
  grant (`login:salt:hash:`) means *no access*; a **legacy three-field** record (written before
  per-user access existed) resolves to *full access*, so an upgrade never silently locks an existing
  user out. There is **no new file and no DB table**; grants live beside the credential and are read
  **fresh per request**, so a change takes effect immediately (no restart, no re-login).
- **The `admin` bypass.** The login **`admin` (exact match) is a superuser** — every registered job
  is available to it, regardless of its stored grant. The bypass is tied to that literal username
  (not a stored role, and not case-folded — a restricted account named `Admin` must not inherit
  superuser access), so a deployment that wants it must name that user exactly `admin` (the install
  seed *prompts* for the name; it does not force it). Any other user sees only the jobs explicitly
  granted to it — a brand-new user sees none until granted.
- **Resilience.** A grant naming a job that no longer exists in the registry is silently ignored
  (the stored set is intersected with the live registry), so a removed job can never grant access.
- **Two layers.** `GET /api/jobs` lists only permitted jobs (so the selector and nav never render an
  inaccessible one), and every data endpoint + the WS handshake independently reject a non-permitted
  `?job=` as above — the frontend gating is a convenience, the endpoint check is authoritative.

**How to give a new job a web presence.** (1) Add its runnable job to `tgagent.jobs.registry`
(a collector change — its tables ship as `sql/NNNN_<job>_*.sql`). (2) Add a `JobDescriptor` to
`JOBS` in `tgagent.jobs.descriptors` with the job's `name`, a display `label`, its `table_prefix`
(= the job name), and its ordered `sections`. **If the job is event-driven** (no poll timer, so its
`<prefix>_cursor` has no `last_polled_at`), also set `liveness_column="last_event_at"` (or whatever
liveness timestamp its cursor carries) — otherwise the heartbeat reads the poll default and degrades
that job's badge to "DB unreachable". The existing data endpoints then serve that job as
soon as a request passes `?job=<name>` (and the job's `<prefix>_dash_*` views / tables exist); no
per-job handler is needed. The selector UI and the data-driven nav live in `web/front/`
(Design-owned stream) and consume `/api/jobs` + the `job` param — this is the backend contract they
build against.

**Registered jobs today.** Two: `fonbet_channels_monitor` (the "Fonbet" job — the registry default,
full `overview`/`dashboard`/`data-export`/admin nav backed by its `_dash_*` views) and
`public_channels_parser` (the "Public channels" job — an `overview` section only, because its
dashboard views and per-job panels are deferred; a stale remembered selection falls back to the
default). A user granted `public_channels_parser` sees it in the selector and can read its
name-prefixed tables via `?job=public_channels_parser` once panels/views exist.

**No reparse endpoint (by design).** The `public_channels_parser` job's manual reparse is driven
**only** by the collector-host CLI `scripts/public_channels.py`, not the panel: the web role is
read-only and the two tiers integrate only through the database, so there is deliberately no
state-changing web endpoint and no write grant for it. (The reparse `report` rows the collector
writes are readable by the panel role via existing `SELECT` defaults, so a future **read-only**
panel view of reparse history would need no new grant.)

## Host prerequisites (the repo never provisions these)

On the **DB host**, before running `web-install`:

1. **PostgreSQL roles** (created outside this repo, see [`DATABASE-SETUP.md`](DATABASE-SETUP.md)):
   - a **read-only** login role (default name `tgagent-web`) with `SELECT` on the collector's
     tables — the panel's runtime connection;
   - the existing **`tgagent` owner** role — used only to apply web schema migrations.
   The panel reaches PostgreSQL over **loopback** (`127.0.0.1:5432`, TLS off — same host).
2. **nginx** installed (`apt install nginx`).
3. A **Let's Encrypt certificate** for `tgagent.samthesuperhero.ru` at
   `/etc/letsencrypt/live/tgagent.samthesuperhero.ru/{fullchain.pem,privkey.pem}` — obtain with
   certbot and set up auto-renewal with an nginx-reload deploy hook:
   ```sh
   sudo apt install certbot python3-certbot-nginx
   sudo certbot certonly --nginx -d tgagent.samthesuperhero.ru   # or --standalone / --webroot
   ```
4. **Python 3.14+** on the host (the venv is built from it).

## Install & update

Clone the repo into `/opt/tgagent-web` on the DB host, then run the wrapper from `web/`:

```sh
sudo git clone https://github.com/samthesuperhero/tgagent.git /opt/tgagent-web
cd /opt/tgagent-web/web
sudo ./web-install
```

`web-install` is idempotent (safe to re-run). It creates the `tgagent-web` user, dirs, config +
secrets, the venv (aiohttp + asyncpg), the systemd unit, runs web migrations (a no-op today),
generates the cookie-signing key, **prompts for the first panel user** (seeded with access to
**every** registered job, so a bootstrap name other than `admin` is not locked out — narrow it later
with `usermod`), publishes the frontend to `/var/www/tgagent-web/front`, and installs + reloads the
nginx site. To update later:

```sh
cd /opt/tgagent-web/web
sudo ./web-update
```

### What web-install asks you

| Prompt | Why it can't be guessed | Enter accepted? |
| --- | --- | --- |
| PostgreSQL port | the DB's loopback port | default `5432` |
| Read-only DB user | the panel's read-only role name | default `tgagent-web` |
| DB owner user (migrations) | the schema-owner role name | default `tgagent` |
| `db-password` (secret) | the read-only role's password (host prerequisite) | no |
| `migration-db-password` (secret) | the owner role's password (host prerequisite) | no |
| First panel **login + password** | the initial user of the panel | no |

The `session-key` secret is never typed — it is **generated** on first install.

### Secrets (all `0400`, in `/etc/tgagent/`)

| File | What it is |
| --- | --- |
| `tgagent-web.db-password` | read-only DB role's password (asked) |
| `tgagent-web.migration-db-password` | `tgagent` owner's password, for migrations (asked) |
| `tgagent-web.session-key` | HMAC key that signs session cookies (generated) |
| `tgagent-web.web-users` | `login:salt:scrypt-hash:jobs` records — the panel's user store (the `jobs` field is the comma-separated job-access grant; see *Per-user job access*) |

## Managing panel users (how-to)

Panel logins live in the `web-users` secret file, one scrypt-hashed record per user. Manage them
with the venv helpers — **run as root** on the DB host (the file lives in the root-owned
`/etc/tgagent`, and is chowned back to `tgagent-web` so the service can read it):

**Add a user** (prompts for a login and password, echo off). Optionally grant job access at the same
time with `--jobs` (comma-separated job names; omit to grant none for a new user, or keep an existing
user's current grant):

```sh
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.useradd
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.useradd <login> --jobs fonbet_channels_monitor
```

**Grant or change a user's job access** (no password change). `--jobs` sets the full list, `--clear`
revokes all:

```sh
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.usermod <login> --jobs fonbet_channels_monitor
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.usermod <login> --clear
```

**Change a user's password** (its job grant is preserved):

```sh
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.passwd <login>
```

**Remove a user:**

```sh
sudo /opt/tgagent-web/.venv/bin/python -m tgagent_web.passwd <login> --remove
```

Job names must be ones that exist in the descriptor registry — today the grantable names are
**`fonbet_channels_monitor`** and **`public_channels_parser`**; `useradd`/`usermod` print the valid
names and refuse an unknown one.
The superuser is the login with the **exact** name `admin` (not case-folded); its grant is ignored
(all jobs are always available to it), so you never need to grant it anything — and a restricted
account named `Admin`/`ADMIN` is an ordinary user, not a superuser. Changes take effect immediately —
the panel re-reads the store on each request; no restart needed. Passwords are never stored or logged
in the clear.

## Configuration

INI at `/etc/tgagent/tgagent-web.ini` (world-readable `0444`, **no secrets**), precedence
defaults → INI → env `TGAGENT_<SECTION>__<KEY>`. Keys are documented in
[`web/back/config.example.ini`](../web/back/config.example.ini): `[http]` (loopback host/port,
heartbeat + monitor cadences), `[postgres]` (read-only role, loopback, TLS off), `[migration]`
(owner user), `[heartbeat]` (`liveness_threshold_minutes`), `[auth]` (session TTL, login rate
limit). A malformed value for a tunable knob falls back to its in-code default (logged); a config
*file* that will not parse fails the start with `EX_CONFIG` (78), like the collector.

## HTTP / WebSocket surface

- `GET /health` → `{"status":"ok"|"degraded","db_ok":…}` (`503` when the DB is unreachable).
- `GET /version` → `{"service":"tgagent-web","version":<VERSION>,"git_sha":…}`.
- `POST /api/login` `{username,password}` → sets the session cookie; `POST /api/logout`;
  `GET /api/me`. All `/api/*` (except login) and the WebSocket require the cookie.
- `GET /api/jobs` → `{"jobs":[{name,label,sections:[{view,label,admin}]}],"default":"<name>"}` — the
  **job selector + per-job nav model** (see [Multi-job model](#multi-job-model-job-selector)), a
  DB-free read of the shared descriptor registry **filtered to the signed-in user's permitted jobs**;
  the server-only `table_prefix` is never exposed.
  Every data endpoint below also accepts an optional `?job=<name>` (absent ⇒ the user's default job;
  unknown **or not permitted** ⇒ `400`, the two indistinguishable).
- `GET /api/channels?job=` → `{"channels":[{"id":<channel_id>,"name":"<title|@username|id>"}]}` — the
  selected job's watched channels, for the export picker.
- `GET /api/channels/{channel_id}/export.xlsx?job=&since=&until=` → an **XLSX download** of that channel's
  stored posts (album-collapsed rows: channel, dates in MSK, type, contents, hashtags, views,
  comments, likes, permalink). `since`/`until` are optional `YYYY-MM-DD`, interpreted at
  **Europe/Moscow** day boundaries (`until` inclusive of its whole MSK day); default = the whole
  channel. The response body is the workbook itself — `Content-Type:
  application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `Content-Disposition:
  attachment` — the **only non-JSON success response**; failures still use the JSON envelope
  (`400` bad date/id **or a job the user may not access**, `404` unknown channel, `503` DB
  unavailable). Available to any signed-in user **for the jobs they may access** (see *Per-user job
  access*). DB-only, read-only role — never touches Telegram.
- `GET /api/dash/channel-monthly?job=&channel_id=&since=&until=` → `{"rows":[{month_msk, channel_id,
  channel_name, messages, views, reactions, comments}]}` — per-channel, per-calendar-month **totals**
  (message/view/reaction/comment counts; an album counts as one post) for the analytics Dashboard, a
  straight read of the selected job's monthly-totals view (`<prefix>_dash_channel_monthly`; SQL view
  0009 for the default `fonbet_channels_monitor`). All params are optional — the panel fetches the
  full dataset once and filters client-side; `since`/`until` select **whole MSK months by overlap**
  (a partial month at a range edge is returned in full, since the view is month-grained), and
  `comments` is `0` (not null) at this grain. `400` bad `job`/`channel_id`/date, `503` DB
  unavailable (a `?job=` the user may not access is a `400`); empty ⇒ `{"rows":[]}`. Any signed-in
  user, **for the jobs they may access**; DB-only, read-only.
- `GET /api/dash/hashtags/channel-monthly?job=&channel_id=&since=&until=` → `{"rows":[{month_msk,
  channel_id, channel_name, tag, messages, views}]}` — the **hashtag-grain sibling** of the totals
  endpoint above (same month × channel grain plus a single `tag` per row, `#`-prefixed and
  lowercased), feeding the Dashboard's hashtag-distribution lane (F). A straight read of the selected
  job's hashtag-monthly view (`<prefix>_dash_channel_hashtag_monthly`; SQL view 0008 for the default
  job) restricted to single tags (`tag_count = 1`): a multi-tag post contributes to **each** of its
  tags; untagged posts and multi-tag combination rows are excluded. Same optional params,
  whole-MSK-month overlap bounds, auth, and error posture (`400`/`503`, empty ⇒ `{"rows":[]}`) as the
  totals endpoint — the two share one handler. The frontend contract declares further dashboard
  endpoints not yet built.
- `GET /api/ws?job=` — WebSocket. Server pushes `{"type":"heartbeat","ts":…,"payload":{collector_live,
  db_ok, last_poll_msk, last_write_msk, seconds_since_poll}}` on connect and every ~10 s. `job` is
  read at handshake (absent ⇒ the user's default job; unknown **or not permitted** ⇒ `400` before
  the upgrade) and scopes **every** heartbeat on that socket; the steady cadence is **per-job** — the
  hub fans out by job, so each client gets only its selected job's liveness (one DB read per job that
  has a connected client). The grant is re-checked each tick, so a job access **revoked
  mid-connection** closes the socket within one interval rather than lasting its whole life.

Errors use the shared envelope: `{"error":{"code","message","details"}}` (CONTRACTS §3).

**Export a channel to XLSX (how-to).** In the panel, pick a channel (and optionally a start/end
date), then download — or hit the endpoint directly while signed in, e.g.
`curl -b "$COOKIE" -OJ https://…/api/channels/1234567890/export.xlsx?since=2026-01-01`. The workbook
is generated on demand from the DB (rows collapsed and the workbook written in one worker thread, so
the event loop is never blocked) and matches `scripts/export_channel_posts.py`'s columns, minus
live-only fields the collector hasn't persisted yet. Rows are ordered **newest post first** (posting
date descending); the sheet has no auto-filter or frozen header row, and the `Date`/`Edited` columns
hold Moscow-local times (see `docs/DECISIONS.md`).

## nginx

The site config is maintained in-repo at
[`web/nginx/tgagent.samthesuperhero.ru.conf`](../web/nginx/tgagent.samthesuperhero.ru.conf) and
copied verbatim to `/etc/nginx/conf.d/` by `web-install`/`web-update` (which run `nginx -t` and
reload on change). It redirects 80→443, terminates TLS, serves the SPA from
`/var/www/tgagent-web/front` (published by the install hook — the `0750` checkout is not
nginx-readable), and proxies `/api/*` + `/api/ws` to `127.0.0.1:8477`. An `internal`
`/protected/` location + `X-Accel-Redirect` is reserved for future file downloads.

Static responses carry `Cache-Control: no-cache`, so browsers always revalidate against
nginx's `ETag`/`Last-Modified` (cheap `304`s when unchanged) instead of serving a stale asset
after a deploy — necessary because the frameworkless SPA has no build step and its asset
filenames are not content-hashed. The header is set inside `location /` (which also re-asserts
the server-level security headers, since nginx's `add_header` stops inheriting once a location
declares its own); `/api/*` proxy responses are unaffected.

## Downloads (reserved)

For a future feature where the panel serves files (static or dynamically generated): the backend
authorizes a request and returns `X-Accel-Redirect: /protected/<path>`; nginx streams the file
from `/var/lib/tgagent-web/downloads/` (the `internal` location is already in the site config).
No download endpoints exist yet.
