# Conventions

> Engineering standards `tgagent` follows, inherited from the `jobsearcher` project and
> adapted for **a single standalone service**. This doc is the reference for the
> install/update contract and service scaffolding. See [`CLAUDE.md`](../CLAUDE.md) for
> the binding rules.

## 1. Repository layout

`tgagent` is a single service; the **repo root is the service**. Standard layout:

```
tgagent/
├── README.md               # project docs (required)
├── CLAUDE.md               # binding rules
├── VERSION                 # SemVer, single source of truth (required)
├── install                 # bash wrapper -> bootstraps install.py under a qualifying python (executable in git)
├── install.py              # idempotent installer (required)
├── update                  # bash wrapper -> bootstraps update.py under a qualifying python (executable in git)
├── update.py               # idempotent updater (required)
├── dbmigration.py          # idempotent .sql migration runner (PostgreSQL)
├── provision_extra.py      # post-provision hook (runs migrations before the restart)
├── pyproject.toml          # pinned dependencies + tooling config
├── tgagent.service         # systemd unit template
├── config.example.ini      # non-secret config sample -> /etc/tgagent/tgagent.ini
├── sql/                    # NNNN_<job>.sql versioned schema migrations (per-job, prefixed)
├── scripts/                # ad-hoc, run-by-hand admin tools (NOT the service; see scripts/README.md)
├── src/tgagent/
│   ├── __main__.py         # entrypoint: signal handlers, --check, run loop
│   ├── service.py          # the tgagent Service — builds + runs the JobManager
│   ├── jobs/               # the job platform: base.py, manager.py, registry.py, <one file per job>
│   ├── messages.py         # telethon-free message normalization (shared by jobs + admin tools)
│   ├── telegram_read.py    # resolve a channel by id via the account's dialogs (shared)
│   ├── telegram.py         # Telethon user-account client
│   ├── db.py               # asyncpg pool + queries
│   └── runtime/            # generic runtime inherited from jobsearcher (see §10)
│       ├── config.py secrets.py logging.py version.py sdnotify.py runner.py app.py
│       └── provision.py    # idempotent install/update engine (stdlib-only)
├── tests/
└── web/                    # the web-admin tier (service tgagent-web) — deployed on the DB host
    ├── web-install web-update            # bash wrappers (100755) + web_install.py / web_update.py
    ├── nginx/  back/ (aiohttp)  front/ (static SPA)   # see docs/WEB-ADMIN.md
```

The **collector** occupies the repo root as above; the **`web/` subtree** is the companion
web-admin tier, installed as a separate service in isolation from the collector (rule 3).

The `install`/`update` wrappers (and any `.sh` script) must have the executable bit set
**in git** (mode `100755`) so a plain `git pull` yields runnable files on the Linux host.
Because the owner's Windows dev box runs with git's `core.filemode` **off**, a filesystem
`chmod` alone is dropped on commit — set the index bit explicitly with
`git update-index --chmod=+x <file>` and confirm with `git ls-files -s <file>` (expect
`100755`, not `100644`). Wrappers stay LF-only.

## 2. Versioning

- SemVer in `VERSION` (e.g. `0.1.0`). It is the **single source of truth**.
- **Single source of truth means single.** Nothing else restates the current value — not
  a heading, not a status column, not a docstring. A bump updates `VERSION`; it cannot
  update prose. Outside `VERSION` a version number is allowed only as a **constraint**
  (`>=3.14`), a **dated entry** in `docs/DECISIONS.md`, or **migration guidance**.
- **Automatic pre-commit bump (CLAUDE.md rule 8):** before every commit that changes
  code, bump `VERSION` — **PATCH** by default, **MINOR** when the commit adds a feature
  (PATCH resets to `0`), **MAJOR only by explicit human decision**. Staged in the same
  commit. Commits touching only docs/root get no bump.

## 3. Install / update contract (rules 5–6)

Both scripts are **idempotent** — safe to run any number of times, converging to the
desired state; a re-run on an already-correct host makes no changes and exits `0`.

**The target is two commands on a fresh box** — `git clone`, then `sudo ./install` — with
every question the installer cannot answer itself asked *at the prompt*. Two boundaries
make that safe: a value only a human knows is **asked for**, never invented; and the
PostgreSQL account tgagent uses is a **host prerequisite** (rule 9) install never creates
or alters. Inside that database, what tgagent owns — its schema — install *does* provision.

`install.py` (run as root/sudo) provisions from a repo the admin already cloned **into
`/opt/tgagent`** (§4: that checkout is the service's systemd `WorkingDirectory`, and where
the ad-hoc `scripts/` and the `install`/`update` wrappers live). Both scripts **refuse to
run from any other directory** — provisioning from elsewhere would build the venv at
`/opt/tgagent/.venv` while the code stayed put, leaving `/opt/tgagent` with only `.venv` and
the next `update` pulling a checkout the service never reads. (A `--dry-run` warns rather than
failing, so a preview from a dev checkout still completes; the check honours `--opt-root`.)

1. **No `git pull`** — install provisions the checkout as-is; only `update.py` pulls.
2. Create the dedicated **OS user/group** `tgagent` if missing (system account, no login
   shell).
3. Create directories with correct **owners and modes** (§4): `/opt/tgagent`,
   `/var/lib/tgagent`, and the shared `/etc/tgagent/` (`root:root`, `0755`).
4. Install config & secrets in `/etc/tgagent/` (§4):
   - Copy `config.example.ini` to **`/etc/tgagent/tgagent.ini`** without clobbering an
     existing host-edited file, then set owner `tgagent:tgagent` and mode `0444`. A
     declared **`ConfigValue`** (a key with no defensible default) is asked for *only*
     when the file is first created, written in by line-level substitution so the
     example's comments survive.
   - For each declared **`Secret`** (`/etc/tgagent/tgagent.<kind>`): enforce owner
     `tgagent:tgagent` and mode `0400`, and obtain a missing value by **asking on the
     terminal with echo off** (`getpass`, asked twice, written `0400` via `os.open` to a
     temp file then `os.replace`d into place — never briefly world-readable, never a
     symlink target, never half-written). A `getpass` that cannot turn echo off refuses
     to read. Every asked-for secret is a value that **already exists elsewhere** — install
     never generates or sets one. **The one exception is the Telethon `session`**, whose value
     does not exist until an interactive login runs: it is **minted** by the post-provision hook
     (`provision_extra._mint_session` → `python -m tgagent.login` under the venv), then written
     through this same atomic `0400` path — so it is not a declared `Secret` and is never
     `getpass`-prompted (see `docs/DECISIONS.md`). A secret file that holds a value is never
     re-read or overwritten; an **empty** one counts as missing; `--reset-secret <kind>` discards
     a known-wrong value (including `session`, to log in again) — but only once a replacement can
     actually be obtained: the new value is read/minted **before** the stored one is discarded,
     and a reset with no terminal to re-provide it **refuses without destroying** what is stored.
     Without a terminal (or `--non-interactive`), a missing secret — the `session` included —
     **fails clearly**; a secret is never passed on a command line.
5. Install the **systemd unit**; `systemctl daemon-reload`; `enable` (and optionally
   `start`).
6. Create/update the Python **virtualenv** and install pinned dependencies. The service
   is a local-path install, so after the dep resolve it is **force-reinstalled**
   (`--force-reinstall --no-deps --no-cache-dir`) — otherwise `update` would see the
   static distribution version as "already satisfied" and ship stale code.
   - **Interpreter selection (plug-n-play).** The venv is built from the **newest
     venv-capable interpreter on the host that satisfies `requires-python`**, discovered
     dynamically (every `python3` / `python3.N` on `PATH`), not blindly from whatever ran
     the script — so a newer Python installed beside an older distro default is picked up
     automatically, and one that can't build a venv (missing its `-venv` package) doesn't
     shut out an older ready one. **The choice is logged**, loudly (`NOTE:`) when the
     default `python3` was too old, superseded, or unable to build a venv. `requires-python`
     is the authoritative floor. `select_venv_python` in `provision.py` is the single
     authority (scan, pick, and notice); the bash wrappers only bootstrap the script under
     *a* qualifying interpreter and restate `3.14` only as a constraint. Selection is
     deferred until a rebuild is actually needed, and a rebuild records a change so `update`
     restarts onto the new interpreter.
   - **An existing venv is left on its interpreter while it still meets the floor**
     (idempotent — a healthy venv is never rebuilt just because a newer minor appeared); it
     is rebuilt (`python -m venv --clear`) only when that interpreter has gone
     missing/unusable or dropped below the floor. If nothing on the host qualifies, the run
     fails with the interpreters it saw and the fix.
7. Run the **post-provision hook** (`provision_extra.py`): **DB migrations** first (under
   the venv, which has `asyncpg`) so the schema is reconciled *before* new code runs in
   front of it. A hook that raises aborts the run **without restarting** — a service still
   on old code beats one running new code against an unreconciled host.
8. Set final ownership and permission modes; decide the restart.

*(Inherited steps tgagent does not use: inter-service **contract vendoring** and
**RabbitMQ topology** provisioning — deferred, see §§8–9.)*

`update.py` (run as root/sudo):

1. `git pull` on its own.
2. **Re-exec itself once when the pull advanced `HEAD`**, before touching the host (it
   imports the provisioner and `provision_extra` at module load, i.e. before the pull; the
   child carries an internal `--pulled` that skips the pull and inherits the "code changed"
   signal). `install.py` never pulls, so it never re-execs.
3. Idempotently reconcile everything above (deps, unit, dirs, modes, migrations), then
   `daemon-reload` and **restart only if the unit, code, config, or schema changed**.
   `--no-restart` defers the restart (persisted to
   `/var/lib/tgagent/.pending-restart`, re-armed next run); `--start` forces it. **A
   restart onto a config the service cannot parse is refused** — `update` leaves a clean
   template at `tgagent.ini.new` and the running service keeps its in-memory config; the
   unit's `ExecStartPre --check` enforces the same gate on every start.

Conventions for both:

- Accept `--dry-run` and `--verbose`; parse with `allow_abbrev=False`.
- **Never overwrite an existing secret file** a human may have edited (`--reset-secret
  <kind>` is the one exception, and it discards rather than edits). Ask **before**
  creating anything: a first-install config is written once, after the last answer.
- **A live config is reconciled key-by-key, never value-by-value.** `update` merges into
  `/etc/tgagent/tgagent.ini` every key the example carries and the host lacks (with its
  comment block, keeping the example's ordering), and flags any live-only key with a
  single `# [update] not in config.example.ini` comment. **No value is ever changed** and
  no key removed. The pre-merge file is kept as `tgagent.ini.bak`. The merge is
  re-parsed with `configparser` and compared before a byte is written; anything that
  fails falls back to a `tgagent.ini.new` sibling with a warning.
- Prefer the standard library + `subprocess` for `systemctl`, `useradd`, etc. Keep the
  installer's own dependencies minimal (it runs as root before the venv exists, so
  `runtime/provision.py` and the thin `install.py`/`update.py` import **pure stdlib
  only** — no aiohttp/asyncpg at that layer).
- **Document the split** in `README.md`: the two fresh-box commands, a "what install asks
  you" table, and a "who-does-what" table (one row per host object).

## 4. Filesystem & user layout on the host (rule 9)

Owner-mandated for the deployed runtime service (dedicated OS user `tgagent`).

| Path | Purpose | Owner:Group | Mode |
| --- | --- | --- | --- |
| `/opt/tgagent/` | prod code (git checkout) | see below | `0750` |
| `/opt/tgagent/.venv/` | virtualenv | `tgagent:tgagent` | `0750` |
| `/etc/tgagent/` | shared config + secrets dir | `root:root` | `0755` |
| `/etc/tgagent/tgagent.ini` | config (INI) | `tgagent:tgagent` | `0444` (`-r--r--r--`) |
| `/etc/tgagent/tgagent.ini.bak` | config as it was before `update` last merged | `tgagent:tgagent` | `0444` |
| `/etc/tgagent/tgagent.<kind>` | secret (`api-hash`, `db-password`, `session`) | `tgagent:tgagent` | `0400` (`-r--------`) |
| `/var/lib/tgagent/` | persistent data/artifacts | `tgagent:tgagent` | `0750` |
| `/var/lib/tgagent/.pending-restart` | restart reasons a run recorded but did not act on | `root:root` | `0600` |
| `/run/tgagent/` | runtime (sockets/pids) via `RuntimeDirectory` | `tgagent:tgagent` | `0750` |

- The `/opt/tgagent/` **directory itself** is chowned to `tgagent` (`0750`); the
  checked-out files inside stay `root`-owned and readable, and only deploy-time artifacts
  the service must own (`.venv/`) are chowned. `.git` stays `root`-owned (update's
  `git pull` runs as root).
- **Config files are world-readable (`0444`) and MUST contain no secrets.** Secrets live
  only in the `0400` files, readable by `tgagent` and root.
- The shared `/etc/tgagent/` is created and owned by `root` (via `install.py`), **not**
  via systemd `ConfigurationDirectory=` (which would chown it to one user).
- Logs go to **stdout → journald** (`journalctl -u tgagent`); no bespoke log files.

## 5. systemd unit conventions

```ini
[Unit]
Description=tgagent
After=network-online.target
Wants=network-online.target
# A config that will not parse is a permanent failure: cap restarts so a broken
# tgagent.ini parks the unit in `failed` (visible) instead of crash-looping forever.
StartLimitIntervalSec=60
StartLimitBurst=4

[Service]
Type=notify                 # sd_notify readiness; else Type=simple
User=tgagent
Group=tgagent
WorkingDirectory=/opt/tgagent
# Refuse to start on a config that will not load: --check validates it and exits 78
# (EX_CONFIG), so a malformed tgagent.ini fails the start (labelled) rather than
# crash-looping ExecStart on an unreadable traceback.
ExecStartPre=/opt/tgagent/.venv/bin/python -m tgagent --check --config /etc/tgagent/tgagent.ini
ExecStart=/opt/tgagent/.venv/bin/python -m tgagent --config /etc/tgagent/tgagent.ini
Restart=on-failure
RestartSec=3
RestartPreventExitStatus=78  # EX_CONFIG: a config error is permanent — never restart into it
TimeoutStopSec=30            # allow graceful drain before SIGKILL
RuntimeDirectory=tgagent
StateDirectory=tgagent
# Config & secrets live in the shared /etc/tgagent/ (managed by install.py), so do NOT set
# ConfigurationDirectory= here. Hardening (add as appropriate): NoNewPrivileges,
# ProtectSystem=strict, ProtectHome=true, PrivateTmp=true, ReadWritePaths=/var/lib/tgagent

[Install]
WantedBy=multi-user.target
```

`TimeoutStopSec` MUST leave enough time for graceful shutdown (§6).

## 6. Graceful shutdown (rule 4)

The service:

- Installs asyncio signal handlers for **SIGTERM** and **SIGINT** that set a shared
  "stop" event (no heavy work in the handler).
- On stop: stops accepting new work, drains/cancels in-flight tasks, closes connections
  (Telethon client, asyncpg pool), flushes state, then exits `0` — within `TimeoutStopSec`.

```python
import asyncio, signal

async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async with build_service() as svc:   # opens Telethon client + DB pool
        await svc.start()
        await stop.wait()
        await svc.shutdown()             # drain + close, bounded by TimeoutStopSec

if __name__ == "__main__":
    asyncio.run(main())
```

## 7. Python conventions

- Python **3.14+**; asyncio-first. No blocking I/O on the event loop — use async libs
  (§8) or offload to a thread/executor.
- Dependencies declared in `pyproject.toml` (constraint style in §8) and installed into
  the per-service `.venv` by `install.py`.
- Type hints throughout; format/lint with **`ruff`** (`line-length = 100`,
  `target-version = "py314"`).
- **Structured logging to stdout** (journald captures it) — one JSON object per line
  (`ts`, `level`, `logger`, `service`, `msg`, plus any `extra`, plus `exc` on exceptions).
- Tests with **`pytest` + `pytest-asyncio`** (`asyncio_mode = "auto"`, `testpaths =
  ["tests"]`). Tests are hermetic (`runtime.testing.build_test_context()` reads no host
  files), so they run on any OS.

## 8. Dependencies, libraries & version constraints

**Version-constraint style (owner directive).** Pin all third-party dependencies with
**`>=` lower bounds only** — no upper caps, no `==`/`~=`.

**Approved libraries.** Use these; don't introduce an alternative for the same job without
a recorded decision:

| Library | Job | Constraint |
| --- | --- | --- |
| `telethon` | Telegram **full MTProto** user-account client | `>=1.36` (stay on 1.x) |
| `asyncpg` | PostgreSQL driver (async, raw — **no ORM**) | `>=0.30` |
| `pytest`, `pytest-asyncio` | tests | `>=8.0`, `>=0.23` |

**Declare what you import, even when it already arrives** transitively — a transitive that
stops being transitive is a runtime `ImportError` on the host, not a test failure.

**Database access.** PostgreSQL through **raw `asyncpg`** (SQL by hand, no ORM); schema
changes ship as **versioned plain `.sql` migration files** (no Alembic), applied by an
idempotent `dbmigration.py`. Connection is over TLS — see
[`DATABASE-SETUP.md`](DATABASE-SETUP.md) and the config contract in
[`CONTRACTS.md`](CONTRACTS.md) §2.

**Per-job storage.** Each job owns a **bespoke** storage layer — its own tables (and any
views/triggers/indexes), all **name-prefixed with the job name** (e.g.
`fonbet_channels_monitor_message`); jobs never share data tables. A job ships its schema as
`sql/NNNN_<job_name>.sql` and keeps its own DML with the job. What every job *does* share are the
telethon-free helpers in `messages.py` / `telegram_read.py` — normalization and channel
resolution, not storage.

**Adding a job.** Write a module under `src/tgagent/jobs/` (subclass `PollingJob` for a polling
job — implement `poll()` + `next_delay()`; or `Job` directly for an event-driven one), ship its
`sql/NNNN_<job>.sql`, and add it to `jobs/registry.py::build_jobs`. Targets + cadence are code
constants in the job's module (no `[tracking]` config). See `docs/ARCHITECTURE.md` §Concurrency.

**Secret kinds.** `api-hash` (Telegram `api_hash`), `db-password` (PostgreSQL), `session`
(Telethon `StringSession`). Role-named kinds, not a bare `.password` (rule 10).

## 9. Deferred conventions (inherited, not used yet)

Kept so tgagent can grow into them without re-deciding. If any is adopted, follow the
`jobsearcher` convention it came from and record the decision.

- **HTTP surface — `/health` + `/version` via aiohttp.** The **collector** stays a pure
  worker (no HTTP server, no `aiohttp` dependency). The inherited HTTP+WebSocket convention
  is **realized by the web-admin tier** (`web/back`, service `tgagent-web`) — an aiohttp
  service with `/health` + `/version`, a session-cookie auth surface, and a heartbeat
  WebSocket. See [`../docs/WEB-ADMIN.md`](WEB-ADMIN.md) and `CONTRACTS.md` §4.
- **Web frontend** — realized by the web-admin tier (`web/front`): pure static HTML/CSS/JS,
  no build step, responsive, served by nginx, with graceful `fetch`/WebSocket error
  handling. **Message queue (RabbitMQ / `aio-pika`)** and **inter-service contracts &
  vendoring** (`contracts.toml`, `vendor/`): none used yet.
- **Second service via the same engine.** The web tier reuses `runtime/provision.py` through
  thin `web/web-install.py` / `web/web_update.py` wrappers (service `tgagent-web`,
  `service_root=web/back`, `repo_root=`the checkout) — the provisioner distinguishes the two.
  It installs in isolation from the collector (rule 3's isolation invariant); the wrappers
  `web-install` / `web-update` are committed `100755` like `install` / `update`.
- **AI inference:** call the provider's HTTP JSON API directly (raw `aiohttp`), never the
  `openai` SDK; for Anthropic/Claude, consult the `claude-api` skill first.

## 10. Inherited runtime (`src/tgagent/runtime/`)

The generic runtime is **ported from `jobsearcher`'s shared `jobsearcher_service`
package** (adapted: `/etc/tgagent`, env prefix `TGAGENT`, no service segment). It provides
config/secrets loading by name (`config.py`, `secrets.py`), structured logging
(`logging.py`), version reporting (`version.py`), `sd_notify` readiness (`sdnotify.py`),
the asyncio entrypoint + signal handling + graceful shutdown (`runner.py`), the `Service`
base (`app.py`), and the idempotent install/update engine (`provision.py`). Treat these as
inherited infrastructure — fix bugs and adapt to tgagent's needs, but don't rebuild them
from scratch, and keep `provision.py` and its `__init__` chain **import-light (pure
stdlib)** so `install.py` can import it as root before the venv exists.
