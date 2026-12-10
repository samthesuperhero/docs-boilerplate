# Contracts

> **Status:** Draft (2026-07-07). Conventions every service should follow so they
> interoperate. Specifics marked **[draft]** will firm up as services are built.
> When a contract changes in a breaking way, bump the affected service versions and
> note it in [`DECISIONS.md`](DECISIONS.md).

## 0. Contract-services & the vendoring model (rule 10)

Inter-service communication is governed by **three versioned contract-services**,
each in its own top-level directory and acting as the single source of truth for one
protocol:

| Contract-service (dir) | Covers |
| --- | --- |
| `contract-queue-broker`  | (A) Queue/broker protocol over **RabbitMQ** (vhost `jobsearcher`): exchange/queue & routing-key naming, message envelope, delivery/ack semantics (§8). |
| `contract-http-api`      | (B) HTTP API contract: base conventions (§1), error envelope (§3), shared request/response schemas. |
| `contract-websocket-api` | (C) WebSocket protocol: message envelope (§5), event types, heartbeat/reconnect rules. |

**Definition-only.** A contract-service carries a `VERSION`, a `README.md`, and the
protocol artifacts (schemas / shared models / spec). It does **not** run — no systemd
unit, no OS user, no process (an explicit exception to the runtime parts of CLAUDE.md
rules 4 & 6). Its "deployment" is being vendored into consumers.

**Consumers declare compatibility** in a `contracts.toml` at the service root. The
key is the contract-service directory name; `version` is the SemVer constraint the
service is built against; `target` is where to vendor it (relative to the service
root):

```toml
[contract-http-api]
version = "^1.0"
target  = "vendor/contracts/http-api"

[contract-websocket-api]
version = "^0.3"
target  = "static/js/contracts/websocket-api"   # e.g. a frontend serves it statically
```

**Additive changes are PATCH, deliberately.** Under `0.y` the MINOR *is* the breaking axis,
so adding a routing key or an optional payload field must be a PATCH — bumping MINOR for an
addition would break every consumer's `^0.y` caret for a change that broke nothing.
(`contract-queue-broker` `0.1.0` → `0.1.1` added `event.hh.login_failed` on exactly this
basis.) This is the one place a contract-service departs from CLAUDE.md rule 9's
"MINOR for a feature": the caret semantics below are what the rule has to serve.

**Compatibility rule (SemVer caret).** A contract at `A.B.C` satisfies `^X.Y.Z`
when: for `X >= 1`, `A == X` and `A.B.C >= X.Y.Z`; for `0.y` contracts MINOR is the
breaking axis (`^0.3` ⇒ `>=0.3.0,<0.4.0`). `install.py`/`update.py` read
`contracts.toml`, look up each `../<contract-dir>/VERSION`, and **fail with a clear
error** if any is incompatible — no incompatible contract is ever vendored.

**Vendoring.** On a passing check, `install.py`/`update.py` copy the contract's
artifacts into the consumer's `target` directory and record the vendored version so
re-runs are idempotent and drift is re-synced. In the repo the contracts exist
**only** as the isolated contract-services; **vendored copies are deploy-time
artifacts and are never committed** (gitignored). Install/update mechanics:
`docs/CONVENTIONS.md` §9.

## 1. Service metadata (every HTTP service)

Every backend service that exposes HTTP MUST provide:

- `GET /health` — liveness/readiness. `200` with
  `{"status": "ok"}` when healthy; non-2xx or `{"status": "degraded", ...}`
  otherwise. Cheap, no auth, safe to poll.
- `GET /version` — `{"service": "<name>", "version": "<semver>", "git_sha": "<sha>"}`.
  `version` is read from the service's `VERSION` file (single source of truth).

All request/response bodies are **JSON**, UTF-8, `Content-Type: application/json`.

## 2. Versioning

- **SemVer** per service, stored in a `VERSION` file at the service root — the one
  authoritative source, surfaced via `/version`.
- MAJOR = breaking API/contract change; MINOR = backward-compatible feature; PATCH =
  fix. Bump the version in the same change that alters behavior/contract.
- Services declare which contract version(s) of their peers they require in their
  own `README.md`.

## 3. Error envelope [draft]

Non-2xx JSON responses use a consistent shape:

```json
{
  "error": {
    "code": "vacancy_not_found",
    "message": "Human-readable summary.",
    "details": {}
  }
}
```

`code` is a stable machine-readable string; `message` is for humans; `details` is
optional structured context. HTTP status reflects the class of error (400/404/409/
422/500…).

## 4. Configuration contract (rule 11)

- **Config files (11b):** INI format, one shared directory, one flat file per
  service: `/etc/jobsearcher/<service>.ini`. Owned by the service's OS user, mode
  `0444` (`-r--r--r--`, world-readable). Because config is world-readable it MUST
  contain **no secrets**.
- Precedence (low→high): built-in defaults → `/etc/jobsearcher/<service>.ini` →
  environment variables (prefix `JOBSEARCHER_<SERVICE>_...`).
- **Secrets (11c):** one flat file per secret in the same shared directory,
  `/etc/jobsearcher/<service>.<kind>` where `<kind>` ∈ {`token`, `password`, …}.
  Owned by the service's OS user, mode `0400` (`-r--------`, owner-only). Secret
  *values* are never committed; `install.py`/`update.py` enforce owner+mode but do
  not create the value (the admin provides it). When a service needs **more than one
  password** (e.g. PostgreSQL *and* RabbitMQ), give each a **distinct role-named kind**
  rather than the bare `.password` — e.g. the `hh` service's `db-password` /
  `broker-password` (see `DECISIONS.md`, 2026-07-18).
- **Broker & Telegram credentials (rule 13):** the RabbitMQ connection host/port/vhost
  (`jobsearcher`) and username live in the INI config; the RabbitMQ **password** is a
  secret file `/etc/jobsearcher/<service>.password`. Telethon's `api_id`/`api_hash` go in
  config, while its **session string** is a secret `/etc/jobsearcher/<service>.session`.
- **Remote broker over TLS (`[rabbitmq]`):** the same `[rabbitmq]` section reaches a
  **remote** broker, not only the local default. `host`/`port` place it (leave `port`
  blank to derive it from `tls`: `5671` for `amqps`, `5672` for plain amqp); `tls = true`
  connects with `amqps://` and **verifies the broker's certificate
  and hostname**, so `host` must be the certificate's domain, not an IP. `ca_cert` names a
  private/self-signed CA's PEM to trust in place of the system store (leave it unset for a
  public CA such as Let's Encrypt). The CA certificate is public, so its **path** may live
  in config; the broker password stays a secret. Server verification only — no client
  certificate is presented (the username/password is the credential). `install.py` **asks**
  for host/protocol/port on the first run, defaulting to the local broker; a live config is
  never re-prompted, so switching an existing host to a remote broker is a hand edit (flip
  `tls = true`; a blank `port` follows it to `5671`). A private-CA `ca_cert` must be readable
  by the service's own user, not only root — install checks this and refuses a root-only PEM.
- **AI-provider credential (DeepInfra):** the model API **base URL**
  (`https://api.deepinfra.com/v1/inference/`) and chosen model name live in config; the
  per-service DeepInfra API **key** is a secret `/etc/jobsearcher/<service>.token`, sent as
  the `Authorization: Bearer <token>` header. Each service has its own key, and one key
  works for **any** model. The full endpoint is base URL + `<provider>/<model>` (e.g.
  `…/v1/inference/Qwen/Qwen3-Embedding-8B`). Applies to services that call the LLM /
  embedding / reranker API.
- A non-secret `config.example.ini` is committed as documentation of available keys.
- Scope note: this INI rule governs **host service config**. The repo-side
  inter-service dependency manifest (`contracts.toml`, rule 10) is a separate build
  artifact and stays TOML.

## 5. WebSocket contract [draft]

- Endpoint(s) under `admin-api` (e.g. `GET /ws`). JSON message envelope:

  ```json
  { "type": "run.status", "id": "<uuid>", "ts": "<iso-8601>", "payload": { } }
  ```

- Server sends periodic pings / expects pongs (heartbeat) so both sides detect dead
  connections. Clients MUST implement reconnect with backoff and render an explicit
  "disconnected/reconnecting" state (frontend rule 5).
- Errors are delivered as an envelope with `type: "error"` and an error payload
  matching §3.

## 6. Inter-service auth & binding [draft]

- Services bind to `127.0.0.1` (or a private interface) by default; not exposed
  publicly without an explicit reverse proxy.
- Service-to-service calls carry a shared bearer token loaded from host config
  (`Authorization: Bearer <token>`). To be finalized with the transport decision in
  [`ARCHITECTURE.md`](ARCHITECTURE.md).

## 7. Canonical vacancy record [draft]

The normalized shape produced by `llm-normalizer` and stored by `vacancy-store`
(fields provisional):

```json
{
  "id": "<stable-internal-id>",
  "source": "<adapter-name>",
  "source_url": "<url>",
  "source_ref": "<id-on-source>",
  "title": "…",
  "company": "…",
  "location": "…",
  "remote": true,
  "employment_type": "full_time",
  "description_raw": "…",
  "description_normalized": "…",
  "skills": ["…"],
  "compensation": { "min": null, "max": null, "currency": null, "period": null },
  "posted_at": "<iso-8601|null>",
  "first_seen_at": "<iso-8601>",
  "last_seen_at": "<iso-8601>",
  "description_versions": [
    { "version": 1, "hash": "<sha256>", "captured_at": "<iso-8601>" }
  ]
}
```

`description_versions` is how description-change tracking (goal 2) is represented: a
new entry is appended when the captured description hash changes.

## 8. Pipeline events [draft]

The event broker is **RabbitMQ** (rule 13; single vhost `jobsearcher`, client
`aio-pika`). Services communicate via a JSON envelope `{type, id, ts, payload}` on a
single **topic exchange** `jobsearcher`: `command.<service>.<verb>` is service-directed
(bound to the durable queue `<service>.commands`), `event.<service>.<name>` is broadcast.
Pipeline stages publish typed events (`vacancy.collected`, `vacancy.normalized`,
`vacancy.embedded`, `match.created`). The full exchange/queue naming, envelope, and
delivery/ack semantics are owned by the `contract-queue-broker` contract-service (§0).

Two conventions that apply project-wide (contract + `docs/CONVENTIONS.md` §3, rule 13):

- **No AMQP RPC — correlate with a payload `request_id`.** A request command (e.g. hh's
  `get_resumes` / `get_experience`) carries an optional caller `request_id`; the matching
  response event (`event.hh.resumes` / `event.hh.experience`) echoes it. The same id ties a
  solution answer back to its `solution_required` request. A request the responder cannot route
  — an unknown selector, a malformed field — still gets a response event carrying the same id:
  there is no RPC timeout to fall back on, so a query that publishes nothing leaves the caller
  waiting for ever. A periodic **heartbeat** is a broadcast event (`event.hh.heartbeat`, every
  `[heartbeat] interval` seconds) carrying the service's whole status; a monitor binds its own
  queue to consume it. A broadcast reaches consumers the publisher never enumerated, so it
  carries no credential or capability token — a heartbeat reports *that* a human task is
  outstanding, never the resource that would satisfy it.
- **Every queue carries a 30-day `x-expires`, and consumers ensure their queues on every
  start** (not only at install), healing a drifted queue — so the topology stays minimal and
  self-cleaning with no per-resource permissioning or admin cleanup. The heal deletes only the
  queue that failed and logs it (its contents go with it); an *exchange* mismatch is an error,
  not a heal. Consumers read the topology from the vendored contract and mirror none of it —
  a copy in code is how install and start come to declare different arguments, after which the
  heal fires on every boot.
