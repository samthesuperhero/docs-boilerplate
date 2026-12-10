# Contracts

> The interface conventions `tgagent` commits to. Inherited from `jobsearcher`. The
> collector is an HTTP-less worker — its contract is the **config contract**, the **logging
> shape**, and the **error/status conventions** (§§1–3). The **web-admin tier** adds a live
> **HTTP + WebSocket contract** (§4).

## 1. Versioning

- **SemVer** in the root `VERSION` file — the one authoritative source (CLAUDE.md rule 8,
  `CONVENTIONS.md` §2). MAJOR = breaking change; MINOR = backward-compatible feature;
  PATCH = fix. Bump in the same change that alters behavior.

## 2. Configuration contract (rules 9–11)

- **Config file:** INI, one flat file `/etc/tgagent/tgagent.ini`. Owned by `tgagent`,
  mode `0444` (world-readable). Because it is world-readable it MUST contain **no
  secrets**.
- **Precedence** (low→high): built-in defaults → `/etc/tgagent/tgagent.ini` →
  environment variables `TGAGENT_<SECTION>__<KEY>` (uppercase; `__` separates section
  from key; no `__` lands in `[service]`). Values are literal strings (interpolation
  disabled, so a value may contain a bare `%`). A file that exists but won't parse raises
  a `ConfigError` and the process exits `78` (`EX_CONFIG`) instead of crash-looping.
- **Secrets:** one flat file per secret in the same dir,
  `/etc/tgagent/tgagent.<kind>`, mode `0400`, owner-only. Values are never committed;
  `install.py`/`update.py` enforce owner+mode but do not create the value (the admin
  provides it). Kinds: `api-hash`, `db-password`, `session`.
- **Telegram credentials:** `api_id` (a number) lives in `[telegram]` config; `api_hash`
  is the `api-hash` secret; the Telethon **`StringSession`** is the `session` secret
  (minted by the one-time login, grants full account access).
- **PostgreSQL over TLS (`[postgres]`):** `host`/`port`/`database`/`user` live in config;
  the password is the `db-password` secret. TLS **verifies the server's certificate and
  hostname**, so `host` must be the certificate's domain, **not** an IP. `port` may be a
  non-standard (obfuscated) value. `ca_cert` names a private/self-signed CA's PEM to trust
  in place of the system store — leave it **unset for a public CA such as Let's Encrypt**.
  The CA certificate is public, so its *path* may live in config; the DB **password**
  stays a secret. Server verification only (no client certificate; the username/password
  is the credential). Two optional resilience knobs — `connect_timeout` / `command_timeout`
  (seconds; default 15 / 30) — bound connection establishment and per-query time so a stalled
  handshake to the remote DB fails fast instead of hanging on asyncpg's 60 s default; a
  malformed value falls back to the default (logged). Per-*acquire* retry of a transient blip is
  in code, not config. Detail and host setup: [`DATABASE-SETUP.md`](DATABASE-SETUP.md).
- **Per-job knobs:** a job may expose host-tunable settings in its own `[job:<name>]`
  section (e.g. `[job:fonbet_channels_monitor]` — the age-stepped message re-poll cadence
  `refresh_*_minutes` and the separate poll/quiz vote cadence `refresh_poll_*_minutes`), each read
  with an in-code default so the key is optional. Overridable via env as `TGAGENT_JOB:<NAME>__<KEY>`
  — the section's `:` is literal (the first `__` splits section from key). Keys and defaults are
  documented in `config.example.ini`; what a job does not expose there stays a code constant (retune =
  redeploy). A **malformed value** for one knob falls back to that knob's in-code default (logged),
  so a single typo cannot wedge the job — distinct from a config *file* that will not parse, which
  is the hard `EX_CONFIG` exit above.
- A non-secret `config.example.ini` is committed as documentation of available keys.

## 3. Logging & error shape

- **Structured logging:** one JSON object per line to **stdout** (journald captures it):
  `ts` (ISO-8601 UTC), `level`, `logger`, `service` (`"tgagent"`), `msg`, any structured
  `extra`, and `exc` on exceptions. Log level from `[service] log_level`; an unknown level
  never crashes (falls back to INFO and warns once). **Secret values are never logged.**
- **Error envelope** (for any future JSON surface, and a useful internal shape):

  ```json
  { "error": { "code": "session_invalid", "message": "Human-readable summary.", "details": {} } }
  ```

  `code` is a stable machine-readable string; `message` is for humans; `details` is
  optional structured context.

## 4. HTTP / WebSocket contract

The **collector** `tgagent` exposes no HTTP surface (a pure worker). The **web-admin tier**
`tgagent-web` (see [`WEB-ADMIN.md`](WEB-ADMIN.md)) *does*, and it follows the inherited shape —
now **live** for that tier:

- **HTTP service metadata** — `GET /health` → `{"status":"ok"|"degraded","db_ok":…}` (`503` when
  the DB is unreachable); `GET /version` → `{"service":"tgagent-web","version":"<semver>",
  "git_sha":"<sha>"}`; all bodies JSON, UTF-8. Errors use the §3 envelope.
- **Job selector & the `job` param** — the panel is **job-aware**, and job access is **per user**.
  `GET /api/jobs` → `{"jobs":[{"name","label","sections":[{"view","label","admin"}, …]}, …],
  "default":"<name>"}`: the jobs **the signed-in user may access** (in selector order), each with its
  human `label` and its ordered nav `sections` (a `view` slug the SPA maps to `#panel-<view>`, a
  `label`, and a **cosmetic** `admin` hint), plus the `default` job a request with no `job` resolves
  to (the first permitted job; `""` when the user has none). It is a DB-free read of a code registry
  (`tgagent.jobs.descriptors`, shared telethon-free) filtered by the user's grant; the job's SQL
  **table prefix is a storage detail and is never exposed**. Every data route below accepts an
  optional `?job=<name>`: **absent ⇒ the user's default job**, a **permitted** name ⇒ that job (the
  resolved descriptor's table prefix — never the raw value — scopes the SQL), a name that is
  **unknown *or not permitted* ⇒ `400`** — the two are indistinguishable, so the panel never reveals
  that a job outside the user's grant exists. The section `admin` flag is only a UI hint; real
  authorization stays server-side at the data endpoints. `/api/jobs` is session-gated like every
  `/api/*` route.
- **Channel export** — `GET /api/channels?job=` → `{"channels":[{"id","name"}]}` (the picker); `GET
  /api/channels/{channel_id}/export.xlsx?job=&since=&until=` → an XLSX download of that channel's
  stored posts. `job` is the optional job selector above (absent ⇒ default). `since`/`until` are
  optional `YYYY-MM-DD` interpreted at Europe/Moscow day boundaries (`until` inclusive of its MSK
  day). The success body is **binary** (`Content-Type:
  application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `Content-Disposition:
  attachment`) — the only route that departs from JSON-only; **errors still use the §3 envelope**
  (`400` bad/non-permitted job, bad date/id; `404` unknown channel; `503`). Both routes require a
  session and serve only the **jobs the user may access** and are DB-only/read-only. See
  [`WEB-ADMIN.md`](WEB-ADMIN.md).
- **Dashboard analytics** — `GET /api/dash/channel-monthly?job=&channel_id=&since=&until=` →
  `{"rows":[{"month_msk":"YYYY-MM","channel_id","channel_name","messages","views","reactions",
  "comments"}]}`: per-channel, per-calendar-month **totals** (album = one logical post), a straight
  read of SQL view 0009. All params optional (the UI fetches the full set and filters client-side);
  `since`/`until` select **whole MSK months by overlap** — a partial month at a range edge is returned
  in full, since the view is month-grained — and `comments` is `0`, not `null`, at this grain. Empty ⇒
  `{"rows":[]}`. Also accepts the optional `job` selector (absent ⇒ the user's default; a
  non-permitted job ⇒ `400`). Session-gated, scoped to the **jobs the user may access**,
  DB-only/read-only; errors use the §3 envelope (`400`/`503`).
- **Dashboard hashtags** — `GET /api/dash/hashtags/channel-monthly?job=&channel_id=&since=&until=` →
  `{"rows":[{"month_msk":"YYYY-MM","channel_id","channel_name","tag","messages","views"}]}`: the
  **hashtag-grain sibling** of the totals endpoint — same month × channel grain plus a single `tag`
  dimension (one row per single hashtag, `#`-prefixed and lowercased), feeding the Dashboard's
  hashtag-distribution lane. A straight read of SQL view 0008's single-tag branch (`tag_count = 1`),
  so a multi-tag post contributes to **each** of its tags and untagged / combination rows are
  excluded. Same optional params, whole-MSK-month overlap bounds, auth, and error posture as
  `/api/dash/channel-monthly` above (shared handler); empty ⇒ `{"rows":[]}`. Also accepts the
  optional `job` selector. Further dashboard endpoints are declared in the frontend contract
  (`web/front/FRONTEND.md`) but not yet implemented.
- **WebSocket protocol** (`GET /api/ws?job=`) — envelope `{type, ts, payload}`; the server pushes a
  `heartbeat` on connect and on a cadence; aiohttp answers pings; the browser reconnects with
  backoff and re-checks auth on failure. `job` is read **at handshake** (absent ⇒ the user's default;
  unknown *or not permitted* ⇒ `400` before the upgrade) and scopes **every** heartbeat on that
  socket to that job — the immediate
  first frame and the steady cadence alike. The cadence is **per-job**: the hub fans out by job, so a
  client receives only its selected job's liveness (the producer runs one DB read per job that has a
  connected client). To follow a job switch the client reconnects with the new `?job=`.
  **Per-job liveness column.** `collector_live` / `last_poll_msk` / `seconds_since_poll` come from
  `max(<liveness_column>)` on the job's `<prefix>_cursor`. A **poll-based** job advances
  `last_polled_at` (the default); an **event-driven** job has no poll timer and stamps `last_event_at`
  instead. The column is carried by the job's `JobDescriptor` (server-side, validated), so the
  heartbeat reads the right column per job — using the poll default for an event-driven job reads a
  non-existent column and (by design) degrades that job's badge to `db_ok:false` rather than crashing.
- **Auth** — the backend binds `127.0.0.1` (nginx fronts it); every `/api/*` route except login,
  and the WS handshake, requires an HMAC-signed session cookie (keyed by the `session-key`
  secret). Panel credentials are a scrypt-hashed secret file, not a token in config. **Authorization
  is per-user and job-scoped**: each user's `web-users` record carries the set of jobs it may access
  (the login `admin`, **exact match**, is a superuser with access to all; a legacy grant-less record
  resolves to full access), enforced fresh per request at `/api/jobs` and every `?job=` resolution —
  a non-permitted job is indistinguishable from an unknown one (`400`). There is no `403`. See
  [`WEB-ADMIN.md`](WEB-ADMIN.md).
