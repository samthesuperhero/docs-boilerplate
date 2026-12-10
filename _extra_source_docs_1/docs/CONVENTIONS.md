# Conventions

> **Status:** Draft (2026-07-07). Engineering standards every service follows.
> Items marked **[proposed]** are defaults not yet ratified. This doc is the
> reference for the install/update contract and service scaffolding.

## 1. Service directory layout

Each service is a top-level directory; directory name == service name. Standard
layout:

```
<service>/
├── README.md                # per-service docs (required)
├── ARCHITECTURE.md          # only if the service is complex enough to need one
├── VERSION                  # SemVer, single source of truth (required)
├── install                  # bash wrapper -> runs install.py under a >=3.12 python (executable)
├── install.py               # idempotent installer (required)
├── update                   # bash wrapper -> runs update.py under a >=3.12 python (executable)
├── update.py                # idempotent updater (required)
├── pyproject.toml           # or requirements.txt — pinned dependencies
├── <service>.service        # systemd unit template
├── config.example.ini       # non-secret config sample -> /etc/jobsearcher/<service>.ini
├── src/<service>/           # application code (asyncio)
│   ├── __main__.py          # entrypoint; installs signal handlers; runs the loop
│   └── ...
└── tests/
```

The `install`/`update` wrappers and any `.sh` scripts must have the executable bit
set **in git** (mode `100755`) so a plain `git pull` yields runnable files on the Linux
host — the admin runs `sudo ./install`, never `bash install`. `new-service` sets this
automatically for a scaffolded service (it writes the index bit, not just a filesystem
`chmod`). For a wrapper added or fixed by hand: because the owner's Windows dev box runs
with git's `core.filemode` **off**, a filesystem `chmod` alone is dropped on commit — set
the index bit explicitly with `git update-index --chmod=+x <file>` and confirm with
`git ls-files -s <file>` (expect `100755`, not `100644`). Wrappers stay LF-only.

PostgreSQL-connected services additionally carry an idempotent **`dbmigration.py`**
(next to `update.py`) that applies versioned `.sql` schema migrations when one is
required — see §11. Services with no PostgreSQL connection omit it.

Two variations on this layout: **contract-services**
(`contract-queue-broker`, `contract-http-api`, `contract-websocket-api`) use a
reduced, definition-only layout, and any service that **consumes** contracts also
carries a `contracts.toml` plus a gitignored vendored directory — both covered in §9.

## 2. Versioning

- SemVer in `VERSION` (e.g. `0.1.0`). It is the single source of truth and is
  surfaced by the service's `/version` endpoint (see [`CONTRACTS.md`](CONTRACTS.md)).
- **Single source of truth means single.** Nothing else restates the current value —
  not a heading, not a status column, not a docstring, not a second key in a TOML file.
  A bump updates `VERSION`; it cannot update prose, so a restated version is wrong from
  the next commit on and no test catches it. Outside a `VERSION` file a version number is
  allowed only as a **constraint** (`^0.1`, `>=3.9`), a **dated entry** in
  `docs/DECISIONS.md`, **migration guidance** tied to a specific release, or an
  **upstream** version this project does not own. See CLAUDE.md rule 9.
- **Automatic pre-commit bump (CLAUDE.md rule 9):** before every commit, each
  service directory the commit touches gets its `VERSION` bumped automatically —
  **PATCH** by default, **MINOR** when the commit adds a feature (PATCH resets to
  `0`), and **MAJOR only by explicit human decision** (never auto-bumped). The bump
  is staged in the same commit. Commits touching no service get no bump.

## 3. Install / update contract (rules 6–7)

Both scripts are **idempotent** — safe to run any number of times, converging to the
desired state; a re-run on an already-correct host makes no changes and exits `0`.

**The target is two commands on a fresh box** — `git clone`, then `sudo ./install` — with
every question the installer cannot answer itself asked *at the prompt* rather than left as
homework in a runbook. Two boundaries make that safe: a value only a human knows is **asked
for**, never invented; and the accounts a service uses in PostgreSQL and RabbitMQ are **host
prerequisites** (rule 11d) that install never creates or alters. Inside those datastores, what
the service owns — its schema, its exchanges and queues — install *does* provision, with the
service's own credentials.

`install.py` (run as root/sudo on the Linux host) provisions from a repo the admin
already cloned by hand:

1. **No `git pull`** — `install.py` provisions the checkout exactly as the admin
   left it; only `update.py` pulls (below).
2. Create the service's dedicated **OS user/group** if missing.
3. Create directories with correct **owners and modes** (§4): `/opt/jobsearcher/<service>`
   (owned by `<svc>`), `/var/lib/jobsearcher/<service>`, `/run/...`, and the shared
   `/etc/jobsearcher/` (root:root, `0755`).
4. Install config & secrets in the shared `/etc/jobsearcher/` (§4):
   - Copy `config.example.ini` to **`/etc/jobsearcher/<service>.ini`** without
     clobbering an existing host-edited file, then set owner `<svc>:<svc>` and mode
     `0444`. A service may declare **`ConfigValue`** entries — the keys with no defensible
     default — which install asks for *only* when it creates the file, writing the answers
     in by line-level substitution so the example's comments survive.
   - For each expected secret **`/etc/jobsearcher/<service>.<kind>`**, declared as a
     **`Secret`** spec: enforce owner `<svc>:<svc>` and mode `0400`, and obtain a missing
     value by **asking for it on the terminal with echo off** (`getpass`, straight from
     `/dev/tty`, asked twice, written `0400` via `os.open` — to a temp file that is then
     `os.replace`d into place, so it is never briefly world-readable, never a symlink target,
     and never left half-written). A `getpass` that cannot turn echo off **refuses to read**
     rather than take the value in plain sight. Every secret is a value that **already exists
     elsewhere** — the password its database user and its broker user were created with
     (rule 11d), a token a provider issued — so install never generates one and never sets one
     on the account it belongs to. A secret file that holds a value is never re-read,
     re-prompted or overwritten; an **empty** one counts as missing (it is the residue of an
     interrupted write), and `--reset-secret <kind>` discards a stored value the admin knows
     to be wrong. Without a terminal, or under `--non-interactive`, a missing secret **fails
     clearly** — the value must never be passed on a command line, where the shell's history
     and `ps` would both capture it.
5. Install the **systemd unit** file; `systemctl daemon-reload`;
   `enable` (and optionally `start`) the service.
6. Create/update the Python **virtualenv** and install pinned dependencies. The shared
   `jobsearcher_service` base package and the service itself are local-path installs, so
   after the dep resolve they are **force-reinstalled** (`--force-reinstall --no-deps
   --no-cache-dir`) — otherwise `update` would see the static distribution version as
   "already satisfied" and ship stale code into the venv.
7. Resolve inter-service **contracts** (see §9): read `contracts.toml`, verify each
   declared contract's `VERSION` satisfies its required constraint (fail clearly on
   mismatch), then **vendor** (copy) it into the service's target directory.
8. Run the service's **post-provision hook**, if it declared one (below).
9. Declare the **broker topology** the service owns, when it consumes
   `contract-queue-broker`: the shared exchange plus every queue the vendored
   `topology.toml` marks with this service as `owner`, and their bindings. Run under the
   service venv (`python -m jobsearcher_service.brokerprovision`, where the AMQP driver
   lives) with the service's *own* credentials — the vhost and user are prerequisites, and
   that user already holds full permissions inside the vhost (rule 13), so no broker admin
   rights are involved. Doing it here rather than at first start means a queue exists before
   anything publishes to it; a topic exchange silently drops a message with no bound queue.
   **After** the hook, never before: an unreachable broker must not be able to abort a run
   that has already installed new code and not yet migrated the schema that code needs.
   Every network call in this step is bounded by a timeout, and credentials that are refused
   fail at once instead of being retried.

   **Queues carry a 30-day `x-expires` and are ensured on every start (rule 13).** Every queue
   is declared with a 30-day `x-expires` (`[queues.<id>].arguments` in the contract), so a queue
   left unused for a month — a decommissioned or renamed service — is auto-deleted by the broker
   and the topology never accumulates dead queues. Provisioning here is not the only time queues
   are declared: a running broker consumer also (re)declares its owned queues **idempotently on
   every start**, through the shared `jobsearcher_service.brokerprovision.ensure_topology`,
   so a queue always exists before a publish even if it was never installed on this host, and a
   queue whose stored arguments drifted (e.g. one that predates `x-expires`) is healed —
   delete + redeclare — rather than crashing the boot with `PRECONDITION_FAILED`.

   **The heal is narrow, and never silent.** It deletes exactly the queue whose declare failed
   (never every queue the service owns), retries once per queue, and logs `broker_queue_healed`
   naming it — a queue's contents go with it, and this path runs on every boot, so a heal an
   operator cannot see is a data loss they cannot explain. An **exchange** mismatch is reported
   as an error instead: no amount of deleting queues reconciles a changed `type`/`durable`, so
   healing there would destroy the service's queued messages on every restart and still fail.
   Consumers therefore **mirror no part of the topology in code** — not the queue name, not the
   bindings, not `x-expires`, not a routing key. A mirrored value is how install and start come
   to declare different arguments in the first place; a missing vendored contract is an error
   (rule 10), not a cue to fall back on a copy.

   **Queue naming.** A queue is named `<consumer-service>.<class>` (`hh.commands`, `telegram-bot.solutions`)
   and owned by the one service that consumes it. A service's own command inbox is `<self>.commands`
   (binds `command.<self>.*`); an event-subscription queue is `<self>.<purpose>` (binds the
   `event.<producer>.<name>` keys it wants). Add a queue only when a real flow needs it.
10. Set final ownership and file/dir permission modes.

**Post-provision hook.** A service with provisioning the shared steps don't cover — a schema
migration, an extra directory to vendor — passes a callable as
`provision.main(..., post_provision=...)`. `Provisioner.run()` invokes it **after** the venv
and unit are installed but **before** the broker step and the restart decision, and hands it
the live `Provisioner` so it can reuse `vendor_dir()`, `_chown()` and add restart reasons to
`_changes`. The ordering is the point: schema changes must land *before* the restart puts new
code in front of them, and before anything that can fail on a network the schema does not need.
A hook that raises aborts the run without restarting — a service still on old code beats one
running new code against an unreconciled host. `hh/provision_extra.py` is the reference
implementation. What a hook may **not** do is the subject of the next paragraph.

**Provision contents, never accounts.** The line a hook must not cross: a service's
PostgreSQL database and login user, and its RabbitMQ vhost and user, are **host prerequisites**
(rule 11d) — created outside this repo, with passwords install only ever asks for. Nothing in
`install.py`, `update.py`, or a hook may run `CREATE ROLE`, `CREATE DATABASE`, `rabbitmqctl
add_user`, or their management-API equivalents. What lives *inside* those accounts is ours and
is reconciled on every run: the schema (a migration runner), the exchanges and queues (step 9
above). The practical payoff is that provisioning needs no administrator credential anywhere —
the service's own, already-required credentials are enough — so install has nothing privileged
to prompt for, export, or leak.

`update.py` (run as root/sudo):

1. `git pull` on its own.
2. **Re-exec itself once, when that pull advanced `HEAD`** — before touching anything on
   the host. `update.py` imports the provisioner and the service's `provision_extra` at
   module load, i.e. *before* the pull, so without this the reconcile below would run the
   tooling from before the pull and still report `update complete`. The child carries an
   internal `--pulled` (suppressed from `--help`, never typed by hand): it skips the pull,
   and inherits the "code changed" signal so the restart in step 3 still fires.
   `install.py` never pulls, so it never re-execs.
3. Idempotently reconcile everything above to the required updated state
   (deps, unit file, dirs, modes, **re-checked & re-vendored contracts** — §9),
   then `daemon-reload` and **restart the service if the unit, the code, the config, or a
   vendored contract changed** (default). "Code changed" is detected as the checkout's `HEAD`
   advancing during the pull. `--no-restart` suppresses the restart (it is then logged
   as needing a manual restart); `--start` forces a restart regardless of change.
   **A restart onto a config the service cannot parse is refused.** If
   `/etc/jobsearcher/<service>.ini` will not load, no restart (change-triggered *or* `--start`)
   is performed: the running service keeps its in-memory config and the run fails with the fix,
   because restarting would only crash-loop. The merge has already surfaced a clean template at
   `<service>.ini.new`; the owed restart is deferred (like `--no-restart`) and re-armed once the
   config is fixed. The unit's `ExecStartPre` `--check` enforces the same gate on every start,
   including a manual `systemctl restart` after a hand-edit.
   **A restart that is owed outlives the run that could not deliver it.** The reconcile
   happens first and the restart last, so any step in between — a post-provision hook, an
   unreachable broker — aborts with the change already made and unacted on; and because every
   step is idempotent, the admin's re-run finds nothing to redo, records nothing, and prints
   "no restart needed" while the service goes on running against the old state. So the reasons
   are persisted to `/var/lib/jobsearcher/<service>/.pending-restart` (`0600`, root) and
   re-armed by the next run, which deletes the file once it has actually restarted.
   `--no-restart` therefore defers a restart rather than cancelling it.

Conventions for both:

- Accept `--dry-run` and `--verbose`; the bash wrappers invoke with sensible
  defaults. Non-zero exit on failure with a clear message. Parse with `allow_abbrev=False`:
  unknown wrapper flags are forwarded, so an abbreviation that silently resolves to a
  different option (`--config` → `--config-dir`) is a wrong host path, not a usage error.
- Write a secret only from a value the admin just typed at the terminal, and only when no
  value is on the host yet; **never overwrite an existing secret file** that a human may have
  edited (`--reset-secret <kind>` is the one explicit exception, and it discards rather than
  edits). A live *config* is the one file the tooling does rewrite, and only under the
  key-by-key contract in the next bullet. Ask **before** creating anything: a first-install
  config is written once, after the last question is answered, so an abort leaves no
  half-filled file that later runs would treat as host-owned and never offer to complete.
- **A live config is reconciled key-by-key, never value-by-value.** `update` **merges** into
  `/etc/jobsearcher/<service>.ini` every key the example carries and the host file lacks,
  bringing the comment block that documents each one and keeping the example's own ordering;
  and it writes a single `# [update] not in config.example.ini` comment above any key the live
  file has and the example does not. **No value is ever changed** — for a key both files
  carry, the host is the source of truth — and no key is ever removed or commented out: the
  provisioner cannot tell a key the template retired from a local override the admin added
  deliberately, and disabling the latter would break a running host to tidy a file. The
  annotation is *reconciled*, not accumulated: a run strips its own markers and re-inserts
  them for the keys that are orphans now, so a key the example later regains loses its
  marker instead of carrying a false one forever. The pre-merge file is kept as
  `<service>.ini.bak` (`0444`) — byte for byte, which is why the merge preserves the live
  file's own line endings instead of normalising them. An **addition** (not a bare
  annotation) counts as a change for the restart decision, since a new key may carry an
  example default that differs from the code's built-in fallback.
- **The merge is gated, and falls back rather than guessing.** Text surgery is what keeps an
  admin's comments and ordering, but the file is also read by `configparser` — so the merged
  text is re-parsed with `configparser` and compared against the pre-merge one *before* a byte
  is written: every value the old file resolved must still resolve to the same string, nothing
  may be lost, and nothing may appear that was not one of the requested additions. Four kinds
  of addition are dropped before that, each named in the run's output: one the live file
  already inherits from `[DEFAULT]` (appending it would override the admin's default), one the
  live file has **commented out** (that is how a key is disabled), one the example leaves blank
  that install would have *asked* for (a blank value reads as "the answer is nothing" rather
  than "not answered yet"), and one with no line of its own to copy. The `<service>.ini.new`
  sibling is the fallback for everything that does not pass: a host file that will not parse or
  decode, one that is a **symlink** (rewriting it would destroy the link and retarget the
  chmod), and a merge that fails the check above. In every such case `update` warns, touches
  nothing, and drops the template alongside.
- Prefer the standard library + `subprocess` for `systemctl`, `useradd`, etc. Keep
  the installer's own dependencies minimal.
- **Document the split.** Each service's `README.md` opens its install section with the two
  commands a fresh box needs, then a table of **what install asks you** (every prompt, why
  nothing can guess it, and which ones accept Enter), then a **who-does-what** table — one row
  per host object, saying what the admin does by hand and what `install`/`update` do — and
  closes the reference table with an explicit *"what `install` does not do, and who does
  instead"*. The invariant to state: install owns every object that belongs to the service,
  on the filesystem and inside the neighbouring daemons; the admin owns those daemons
  themselves, the values only a human knows, and the decision to start. Tag each numbered
  install step with who performs it. `hh/README.md` is the reference.

## 4. Filesystem & user layout on the host (rule 11)

Owner-mandated for every **deployed runtime service** (each gets a dedicated OS
user/group). Contract-services are definition-only and are **not** deployed here.

| Path | Purpose | Owner:Group | Mode | Source |
| --- | --- | --- | --- | --- |
| `/opt/jobsearcher/<service>/` | prod code (checkout subtree) | `<svc>:<svc>` | `0750` | rule 11a |
| `/opt/jobsearcher/<service>/.venv/` | per-service virtualenv | `<svc>:<svc>` | `0750` | rule 11a |
| `/etc/jobsearcher/` | shared config + secrets dir | `root:root` | `0755` | convention |
| `/etc/jobsearcher/<service>.ini` | config file (INI) | `<svc>:<svc>` | `0444` (`-r--r--r--`) | rule 11b |
| `/etc/jobsearcher/<service>.ini.bak` | the config as it was before `update` last merged into it | `<svc>:<svc>` | `0444` | convention |
| `/etc/jobsearcher/<service>.<kind>` | secret (`.token`, `.password`, …) | `<svc>:<svc>` | `0400` (`-r--------`) | rule 11c |
| `/var/lib/jobsearcher/<service>/` | persistent data/artifacts | `<svc>:<svc>` | `0750` | convention |
| `/var/lib/jobsearcher/<service>/.pending-restart` | restart reasons a run recorded but did not act on; deleted by the restart that does | `root:root` | `0600` | §3 |
| `/run/jobsearcher/<service>/` | runtime (sockets/pids) via `RuntimeDirectory` | `<svc>:<svc>` | `0750` | convention |
| `/var/log/jobsearcher/` | shared parent for bespoke log files | `root:root` | `0755` | convention |
| `/var/log/jobsearcher/<service>/` | bespoke log files, when a service needs them, via `LogsDirectory` | `<svc>:<svc>` | `0700` | convention |

- `/opt/jobsearcher/` is the git checkout of this repo. Each `<service>/` **directory
  itself** is chowned to that service's user (mode `0750`); the checked-out files inside
  it stay `root`-owned and world-readable, and only the deploy-time artifacts the service
  must own — `.venv/` and any vendored directory — are chowned recursively. The repo root
  and `.git` stay `root`-owned (git pull during update runs as root).
- **Config files are world-readable (`0444`) and MUST contain no secrets.** Secrets
  live only in the `0400` `/etc/jobsearcher/<service>.<kind>` files, readable solely
  by the owning service user (and root).
- The shared `/etc/jobsearcher/` dir is created and owned by `root` (via
  `install.py`), **not** via systemd `ConfigurationDirectory=` (which would chown the
  shared dir to a single service user).
- Service OS user naming: `jobsearcher-<service>` (system account, no login
  shell). Logs go to **stdout → journald** (`journalctl -u <service>`); no bespoke
  log files unless a service needs them.
- **`/var/log/jobsearcher/<service>/` is the exception path, not the default.** A service
  earns one only for output journald cannot hold — today that means `hh`'s raw HH API capture,
  which is unredacted by design and therefore must not go anywhere world-readable. The
  directory is declared with systemd `LogsDirectory=` + `LogsDirectoryMode=0700` (which also
  makes it writable under `ProtectSystem=strict`, with no `ReadWritePaths=` entry) **and**
  created by that service's `install.py`, so rule 7 stays true and `--dry-run` shows the whole
  layout. Mode `0700`, and the files inside it `0600`, because such a file holds what journald
  is not allowed to. Structured service logging stays on stdout regardless.

## 5. systemd unit conventions [proposed]

```ini
[Unit]
Description=jobsearcher <service>
After=network-online.target
Wants=network-online.target
# A config that will not parse is a permanent failure, not a transient one: cap restarts so a
# broken <service>.ini parks the unit in `failed` (visible) instead of crash-looping forever.
# Clear once fixed with `systemctl reset-failed <service>`.
StartLimitIntervalSec=60
StartLimitBurst=4

[Service]
Type=notify                 # if using sd_notify; else Type=simple
User=jobsearcher-<service>
Group=jobsearcher-<service>
WorkingDirectory=/opt/jobsearcher/<service>
# Refuse to start on a config that will not load: `--check` validates it and exits 78 (EX_CONFIG),
# so a malformed <service>.ini fails the start (labelled) rather than crash-looping ExecStart on
# an unreadable configparser traceback (runner.py owns --check; <pkg> = <service> with -→_).
ExecStartPre=/opt/jobsearcher/<service>/.venv/bin/python -m <pkg> --check --config /etc/jobsearcher/<service>.ini
ExecStart=/opt/jobsearcher/<service>/.venv/bin/python -m <pkg> --config /etc/jobsearcher/<service>.ini
Restart=on-failure
RestartSec=3
RestartPreventExitStatus=78  # EX_CONFIG: a config error is permanent — never restart into it
TimeoutStopSec=30           # allow graceful drain before SIGKILL
RuntimeDirectory=jobsearcher/<service>
StateDirectory=jobsearcher/<service>
# Config & secrets live in the shared /etc/jobsearcher/ (managed by install.py), so
# do NOT set ConfigurationDirectory= here — it would chown the shared dir to one user.
# Hardening (add as appropriate): NoNewPrivileges, ProtectSystem=strict,
# ProtectHome=true, PrivateTmp=true, ReadWritePaths=/var/lib/jobsearcher/<service>

[Install]
WantedBy=multi-user.target
```

`TimeoutStopSec` MUST leave enough time for graceful shutdown (§6). If a service
uses the watchdog, set `WatchdogSec` and call `sd_notify` accordingly.

## 6. Graceful shutdown (rule 4)

Every backend service:

- Installs asyncio signal handlers for **SIGTERM** and **SIGINT** that set a shared
  "stop" event (do not do heavy work in the handler).
- On stop: stops accepting new work, drains/finishes or safely cancels in-flight
  tasks, closes connections (DB pools, HTTP clients, WS, broker), flushes state,
  then exits `0` — all within `TimeoutStopSec`.
- Reference skeleton:

```python
import asyncio, signal

async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async with build_service() as svc:   # opens pools/clients/servers
        await svc.start()
        await stop.wait()                # run until signalled
        await svc.shutdown()             # drain + close, bounded by TimeoutStopSec

if __name__ == "__main__":
    asyncio.run(main())
```

## 7. Python conventions [proposed]

- Python **3.12+**; asyncio-first. No blocking I/O on the event loop — use async
  libs (see the approved-library catalog in §11) or offload to a thread/executor.
- Dependencies declared in `pyproject.toml` and installed into the per-service
  `.venv` by `install.py`; the version-constraint style and the approved libraries
  are in **§11**.
- Type hints throughout; format/lint with `ruff` (and `black`-style formatting).
- Structured logging to stdout (journald captures it).
- Tests with `pytest` + `pytest-asyncio`.

## 8. Frontend conventions (rule 5)

- Pure static **HTML + CSS + JS**, no build step or framework unless explicitly
  agreed. Served as static files.
- All backend calls via async `fetch` / `WebSocket`.
- **Graceful error handling is mandatory:** request timeouts, retry with backoff
  where sensible, WebSocket auto-reconnect with backoff, and explicit user-visible
  states for loading / empty / error / disconnected. No unhandled promise rejections.

## 9. Contract-services & vendoring (rule 10)

The inter-service contracts — `contract-queue-broker`, `contract-http-api`,
`contract-websocket-api` — are **definition-only** service
directories with a reduced layout:

```
contract-<name>/
├── VERSION        # SemVer of the contract (single source of truth)
├── README.md      # what it is + changelog + compatibility notes
└── <artifacts>    # schemas / shared models / spec — the vendored payload
```

They have **no** systemd unit, OS user, or process (exception to §§5–6 and rules
4 & 6). Any `install.py`/`update.py` they carry is optional and only self-validates
the contract.

**Consuming services** carry a `contracts.toml` (format & compatibility rule in
[`CONTRACTS.md`](CONTRACTS.md) §0) plus a gitignored vendored directory. Their
`install.py`/`update.py`:

1. Read `contracts.toml`.
2. For each entry, read the sibling `../<contract-dir>/VERSION` and verify it
   satisfies the declared constraint; **abort with a clear error** on any mismatch.
3. Copy (vendor) the contract artifacts into the entry's `target` directory and
   stamp the vendored version — idempotent: a re-run at matching versions is a
   no-op; a changed/updated contract re-vendors.

**Never commit vendored copies.** In the repo a contract lives only in its
contract-service dir; the copy inside a consumer is produced at deploy time and is
gitignored (default target root `vendor/`; any other target a service chooses must
also be added to `.gitignore`).

## 10. Service template / boilerplate (rule 12)

Every Python service is created from (inherits) the shared **service template** —
never hand-rolled. The template ships the common runtime so each service inherits it
rather than re-implementing it:

- an asyncio entrypoint wired to run as a systemd service (§5), with SIGTERM/SIGINT
  handling and the graceful-shutdown pattern (§6) already implemented;
- config + secrets loaded at startup **by service name** —
  `/etc/jobsearcher/<name>.ini` and `/etc/jobsearcher/<name>.<kind>` (rule 11 / §4);
- logging configured (structured, stdout → journald);
- the standard layout (§1): `VERSION`, `install`/`update` + `.py`, `<name>.service`,
  `pyproject.toml`, plus a **pre-wired prod-side test suite** ready to run;
- `/health` and `/version` endpoints and other common basics.

Creating a new service = derive from the template and fill in only the
service-specific logic; do not rebuild the shared runtime.

**Status: built** — the template lives in **`template-service-boilerplate/`**
(versioned). It is **definition/tooling-only** — like the contract-services it has no
OS user, systemd unit, or running process (an exception to the runtime parts of rules
4 & 6). It ships **both** inheritance mechanisms:

- **Shared base package `jobsearcher_service`** (`template-service-boilerplate/src/`)
  — the runtime, installed into each service's venv (pip-installed from the sibling
  checkout, **not** vendored — vendoring is contracts-only) and imported by it. Because
  its distribution version is static, `install.py`/`update.py` **force-reinstall** it (and
  the service) so `update` reliably propagates changed source into the venv. It provides:
  the asyncio
  entrypoint + signal handling + graceful shutdown (`runner.py`), the `Service` base
  (`app.py`), config/secrets by name (`config.py`, `secrets.py`), structured logging
  (`logging.py`), the built-in `/health` + `/version` **aiohttp** surface (`http.py`),
  `sd_notify` (`sdnotify.py`), contract compatibility (`contracts.py`), and the
  idempotent install/update logic (`provision.py`).
- **Copy-scaffold generator `new-service`** — renders a thin `<service>/` from
  `skeleton/`, substituting the name. The generated service depends on and imports the
  base package; only `src/<pkg>/service.py` holds service logic. Its
  `install.py`/`update.py` are thin wrappers that import `jobsearcher_service.provision`
  from the sibling checkout (before any venv exists — the base import path is
  aiohttp-free), so provisioning logic lives once.

Service names are hyphenated (`source-collector`); the importable Python package is the
underscore form (`source_collector`, used for `python -m <pkg>` and the unit
`ExecStart`). Create a service with `template-service-boilerplate/new-service <name>`.

**Resolved (2026-07-08):** inheritance mechanism = both (base package + copy-scaffold);
directory name = `template-service-boilerplate`; HTTP framework = `aiohttp`; base
package = `jobsearcher_service`; Python baseline **3.12+**.

## 11. Dependencies, libraries & version constraints

**Version-constraint style (owner directive).** Pin all third-party dependencies with
**`>=` lower bounds only** — no upper caps, no `==`/`~=`. This keeps services on recent
releases without churn. (Exception: inter-service **contracts** use SemVer caret `^` in
`contracts.toml` — a separate mechanism, §9, unrelated to PyPI deps.)

**Where a dependency is declared.**
- The **base package** (`template-service-boilerplate/pyproject.toml`) holds only deps
  **every** service needs: `aiohttp` (the `/health`+`/version` surface) and the test
  tooling. Services inherit these via the `jobsearcher-service` dependency.
- **Per-service** `pyproject.toml` holds that service's own clients (broker, DB, vector,
  Telegram, …) — declared only by the services that actually use them.

**Approved libraries.** The chosen async clients for the project's tools (rule 13,
ARCHITECTURE "Data stores"). Use these; don't introduce an alternative for the same job
without a recorded decision:

| Library | Job | Constraint | Declared in |
| --- | --- | --- | --- |
| `aiohttp` | HTTP server/client (async) | `>=3.9` | base package |
| `aio-pika` | RabbitMQ / AMQP client (async) | `>=9.4` | per-service (broker consumers) |
| `asyncpg` | PostgreSQL driver (async, raw — no ORM) | `>=0.30` | per-service (DB consumers) |
| `qdrant-client` | Qdrant vector-DB client (async) | `>=1.12` | per-service (vector consumers) |
| `telethon` | Telegram **full MTProto** application client | `>=1.36` | `telegram-bot`, `telegram-app` |
| `jsonschema` | JSON Schema 2020-12 validation of third-party API responses | `>=4.23` | per-service (services with vendored response schemas) |
| `referencing` | JSON Schema registry (`$ref` resolution) — jsonschema's own backend | `>=0.35` | per-service, **alongside** `jsonschema` when the code imports it directly |
| `pytest`, `pytest-asyncio` | tests | `>=8.0`, `>=0.23` | base package `[test]` |

**Declare what you import, even when it already arrives.** A module that imports a package
directly declares it, whether or not another dependency happens to install it today — a
transitive that stops being transitive is a runtime `ImportError` on the host, not a test
failure. `hh` declares `aiohttp` (imported by its HTTP client, otherwise pulled in by
`aio-pika`) and `referencing` (imported by its schema loader, otherwise pulled in by
`jsonschema`) for exactly this reason.

Constraint floors are suggested current-minimums; raise a floor when a service needs a
newer feature. Telethon v2 is a breaking rewrite — stay on the 1.x line until a
deliberate MAJOR move.

**Database access.** PostgreSQL is used through **raw `asyncpg`** (SQL by hand, no ORM);
schema changes ship as **versioned plain `.sql` migration files** (no Alembic). A service
that needs migrations carries an idempotent **`dbmigration.py`** next to `update.py` that
applies them — **only** PostgreSQL-connected services have it (§1).

**AI inference (DeepInfra).** LLM (normalization/drafting), embeddings, and reranking all
call **DeepInfra**'s HTTP JSON API — an HTTP **POST** with `Content-Type: application/json`,
request JSON in and response JSON back — using **raw `aiohttp`** (already a base-package
dep). **Do not** use the `openai` SDK or any other client wrapper. Each model's exact
request/response shape is pinned by an explicit **input/output JSON schema** committed under
[`deepinfra-schemas/`](deepinfra-schemas/) — one `<model>.input.schema.json` +
`<model>.output.schema.json` per model. Models: LLM ∈ {`Qwen/Qwen3.6-35B-A3B`,
`deepseek-ai/DeepSeek-V4-Flash`, `deepseek-ai/DeepSeek-V4-Pro`} (final TBD); embeddings
`Qwen/Qwen3-Embedding-8B`; reranker `Qwen/Qwen3-Reranker-8B`. See `docs/ARCHITECTURE.md`.

**Broker, Telegram & AI-provider credentials** are host **secrets** (rule 11c,
`CONTRACTS.md` §4): the RabbitMQ password at `/etc/jobsearcher/<service>.password`, the
Telethon session string at `/etc/jobsearcher/<service>.session`, and the DeepInfra API
token at `/etc/jobsearcher/<service>.token` — never committed. **When a service needs more
than one password** (e.g. both PostgreSQL and RabbitMQ), use **distinct, role-named kinds**
rather than the bare `.password` — the `hh` service uses `db-password` and `broker-password`
(see `DECISIONS.md`, 2026-07-18).
