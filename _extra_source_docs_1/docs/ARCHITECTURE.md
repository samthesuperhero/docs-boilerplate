# Architecture

> **Status:** Mostly proposed (updated 2026-08-20). This describes the intended shape of
> the system. Items marked **[open]** are decisions not yet made. Only the services marked
> **built** in the table below exist; everything else is still a plan. Update this doc as
> services land and decisions are made (log decisions in [`DECISIONS.md`](DECISIONS.md)).

## Goals

Automate a personal job search end to end:

1. **Collect** vacancies from many sources.
2. **Track** each vacancy and how its description changes over time.
3. **Normalize / format** descriptions into a canonical structure via LLM.
4. **Embed & store** to a RAG vector store.
5. **Match & rank** vacancies against the owner's requirements and CVs.
6. **Prepare applications** (tailored cover letters / CV tweaks) via LLM.
7. **Manage** everything through a web admin UI and a Telegram bot.

## Deployment model

- Single Linux host to start; each service is an independent **systemd** unit.
- Each service runs under its **own dedicated OS user** and uses a fixed host layout
  (rule 11): code in `/opt/jobsearcher/<service>/` (owned by the service user),
  config in `/etc/jobsearcher/<service>.ini` (`0444`), secrets in
  `/etc/jobsearcher/<service>.<kind>` (`0400`) — details in
  [`CONVENTIONS.md`](CONVENTIONS.md) §4.
- Services are provisioned and updated by their own idempotent `install`/`update`
  tooling (rules 6–7).
- Backend is Python + asyncio; every backend service handles SIGTERM/SIGINT and
  shuts down gracefully.

### Database administration — the `timeweb-1` cluster

The project's relational store is the **`timeweb-1`** cluster. It listens on `127.0.0.1`
only, so there is no remote `psql`: it is administered through its own **`mcp-postgres`**
endpoint, which runs on the cluster host, connects locally as the cluster-global role `mcp`
(so it can act on any database in the cluster), and exposes privilege-aware tooling over
HTTP.

- Cluster **`timeweb-1`** — endpoint `https://mcp-postgres.samthesuperhero.ru/mcp`,
  bearer-token auth. PostgreSQL 16.13 on Fedora 42; measured tiers `DB_ADMIN` + `OS_CONFIG`
  with `createdb`/`createrole`, so database, role, grant, `postgresql.conf` and
  `pg_hba.conf` changes are all in reach.
- Wired into this repo as the project MCP server **`timeweb-1-mcp-postgres`**
  (root `.mcp.json`, committed) → tools `mcp__timeweb-1-mcp-postgres__*`. The token is
  **not** in the file: the header is `Bearer ${TIMEWEB1_MCP_TOKEN}`, expanded from the
  maintainer's environment, so nothing secret is committed. The maintainer sets that
  variable (`setx TIMEWEB1_MCP_TOKEN "..."` on Windows) and approves the server once.
- Read-only tools are pre-approved in `.claude/settings.json`. Everything that mutates —
  `execute_sql`, `execute_batch`, `create_database`, `create_role`, `grant`/`revoke`,
  the config/HBA writers, `admin_sql`, and the backend signals — prompts every time, by
  design.
- The endpoint re-measures its privileges before every call. Open a session with
  `get_capabilities`, pick the target with `use_database`, read with `run_read_query`.
- **The project's first database is `jobsearcher-hh`** (created 2026-08-20; the cluster
  otherwise holds `apiauth`, `apiweeek`, `plutonium`, `postgres`, `vpsfleet` — all foreign to
  this project). It is owned by the like-named login role `jobsearcher-hh`, which `hh` uses as
  its `[postgres] user`/`database` (`hh/config.example.ini`). Because the cluster is shared with
  unrelated applications, keep this project's changes scoped to its own databases and roles.
- **One database per service, one role per database, named `jobsearcher-<service>`.** Each such
  role is confined to its own database by a single `pg_hba.conf` line —
  `host jobsearcher-<service> jobsearcher-<service> 127.0.0.1/32 scram-sha-256` — with no
  `host all` fallback, matching how the cluster's other applications are already fenced off.
  That HBA rule is the actual boundary: `PUBLIC` retains PostgreSQL's default `CONNECT`/`TEMP`
  on every database in the cluster, and revoking it is left alone so the foreign applications
  are not disturbed. The role is plain `LOGIN` — no `SUPERUSER`, `CREATEDB`, `CREATEROLE`, or
  group memberships — and owning the database is what lets its `dbmigration.py` create tables
  (on PG 15+ `public` is owned by `pg_database_owner`, so the owner needs no extra grants).
  The password is a host secret (`/etc/jobsearcher/<service>.db-password`, rule 11c), never
  committed.
- **Schema changes stay with the services.** Each PostgreSQL-connected service creates and
  migrates its own schema through its idempotent `dbmigration.py`
  ([`CONVENTIONS.md`](CONVENTIONS.md) §11); the MCP endpoint is for *cluster*-level
  administration — databases, roles, grants, server config, observability — never for
  hand-applying migrations.

## Service decomposition (proposed)

> **⚠️ Not confirmed.** The service set, names, and boundaries below are an
> unapproved first-draft proposal. They will change and require owner sign-off
> before implementation.

```
                     ┌──────────────────────────────────────────────────────┐
                     │                    orchestrator                       │
                     │      (schedules & coordinates pipeline runs)          │
                     └───────┬───────────────┬───────────────┬──────────────┘
                             │               │               │
  sources ──▶ source-collector ──▶ vacancy-store ──▶ llm-normalizer ──▶ embedder ──▶ rag/vector store
                                        │                                    │
                                        ▼                                    ▼
                                     matcher  ◀───────────────────────────────
                                        │
                                        ▼
                              application-preparer
                                        │
              ┌─────────────────────────┼─────────────────────────┐
              ▼                         ▼                          ▼
          admin-api  ◀──────────  admin-web (static)          telegram-bot
        (HTTP + WS)
```

| Service | Responsibility | Status |
| --- | --- | --- |
| `hh` | HH (hh.ru) source: **multi-account** (one authenticated email-OTP session per applicant email in `[hh] accounts`, self-renewing via the HH refresh grant), randomized vacancy search, and resume/experience queries (`get_resumes` / `get_experience`, the latter filtered by CV linkage); persists tokens/state in Postgres. A **pure worker** — no HTTP surface; the required RabbitMQ command plane is its only communication layer. Every command carries a `profile` (= email); it publishes a status **heartbeat** (`event.hh.heartbeat`) and hands OTP/captcha off to the `telegram-bot` solver. **Persists** each search reply's vacancy summaries to Postgres (`hh_vacancy`, one row per vacancy *version* keyed by `(vacancy_id, published_at, content_hash)` — `content_hash` a frozen essence hash of the title + snippet — with the full item in a `raw jsonb` tail); unified-format *writing* via the shared formatter library is still pending. | **built** |
| `source-collector` | Fetch/scrape vacancies from *other* sources via pluggable per-source adapters; emit raw vacancy records. (HH is handled by the standalone `hh` service.) | proposed |
| `vacancy-store` | Canonical persistence of vacancies; description **version history**; dedup; change detection & comparison. (Interim: `hh` already persists its own HH search-summary versions to `hh_vacancy`; this service is the eventual cross-source home.) | proposed |
| `llm-normalizer` | Turn raw descriptions into a canonical structured schema (title, company, location, skills, comp, etc.) via LLM. | proposed |
| `embedder` | Compute embeddings for normalized vacancies (and CVs) and upsert to the vector store. | proposed |
| `rag-store` | Vector DB + thin retrieval API. **[open]** may be just the DB + a library rather than a standalone service. | proposed |
| `matcher` | Retrieve + score vacancies against the owner's requirements/CVs; produce ranked matches. | proposed |
| `application-preparer` | Generate tailored application materials via LLM (cover letter, CV adjustments). | proposed |
| `admin-api` | HTTP + WebSocket backend for the admin UI; exposes pipeline control, status, data. | proposed |
| `admin-web` | Pure static HTML/CSS/JS admin front end (talks to `admin-api`). | proposed |
| `telegram-bot` | Telegram **bot** interface (bot session, via **Telethon**). The human-in-the-loop **solver**: owns `telegram-bot.solutions` (binds `event.*.solution_required` / `event.*.solution_cancelled`), fronts the owner over Telegram for OTP/captcha (hh delivers the captcha **image** in the event, so the owner never opens an hh.ru link), and replies on the requesting service's command plane (for hh: `command.hh.submit_code` / `command.hh.captcha_solution` with the deciphered text, echoing `request_id`). Also an **hh control front-end**: `/login`, `/logout`, `/status` (from `event.hh.heartbeat`, on `telegram-bot.status`), `/resumes`, `/experience` (`get_resumes`/`get_experience`, correlated by `request_id` on `telegram-bot.replies`). Broker-only worker; in-memory state, no DB. | **built** |
| `telegram-app` | Telegram **application** client — **full user-account MTProto** via **Telethon**. One of two Telegram services; purpose TBD. | proposed |
| `orchestrator` | Schedule parsing runs and drive items through the pipeline. **[open]** could initially fold into `admin-api`. | proposed |

> **Contract-services** (`contract-queue-broker`, `contract-http-api`,
> `contract-websocket-api`) are a separate, **definition-only** category — versioned
> protocol sources of truth that are vendored into the runtime services above (rule
> 10, [`CONTRACTS.md`](CONTRACTS.md) §0). Directory names and governance model
> confirmed by owner 2026-07-07. `contract-queue-broker` is **built** — the RabbitMQ
> topology consumed by `hh` and `telegram-bot`; the other two remain proposed.

> **Reference material.** Reverse-engineered HH (hh.ru) mobile-API docs and a versioned
> auth-flow spec are vendored (git subtree, read-only mirror) at [`hhtracker/`](hhtracker/) —
> the reference behind the **`hh`** service (built; see the service list above and
> [`DECISIONS.md`](DECISIONS.md), 2026-07-18). Refresh:
> `git subtree pull --prefix=docs/hhtracker hhtracker main --squash`.

## Pipeline (happy path)

1. `orchestrator` triggers `source-collector` (on schedule or on demand).
2. `source-collector` fetches from each enabled source adapter → raw records →
   `vacancy-store`.
3. `vacancy-store` dedups, assigns stable IDs, and records a new **description
   version** when a known vacancy's text changed.
4. New/changed vacancies flow to `llm-normalizer` → canonical structured record.
5. `embedder` embeds the normalized record → upsert to the vector store.
6. `matcher` scores against the owner's requirements/CVs → ranked matches.
7. High-scoring matches are surfaced in `admin-web` / `telegram-bot`; the owner can
   trigger `application-preparer` to draft materials.

## Cross-cutting concerns

- **Inter-service communication** — governed by three **versioned contract-services**
  (rule 10): `contract-queue-broker` (A), `contract-http-api` (B),
  `contract-websocket-api` (C). Each is the single source of truth for its protocol,
  is **vendored** into consumers by `install.py`/`update.py` behind a compatibility
  check, and is never committed in vendored form. Frontend↔backend is HTTP + WS
  (rule 5). See [`CONTRACTS.md`](CONTRACTS.md) §0. **[decided 2026-07-08]** the concrete broker behind `contract-queue-broker` is
  **RabbitMQ** (single vhost `jobsearcher`, minimal authz — CLAUDE.md rule 13; Python
  client **`aio-pika`**); the HTTP framework is **`aiohttp`**.
- **Shared code** — **[decided 2026-07-08]**. Non-protocol shared code (the asyncio
  runtime, config/secrets/logging helpers, `/health`+`/version`, provisioning) lives
  in the **`jobsearcher_service`** base package inside `template-service-boilerplate/`
  (a library, **not** a systemd service), installed into each service's venv by its
  `install.py`. Inter-service **protocol** sharing stays with the contract-services +
  vendoring model above. See [`CONVENTIONS.md`](CONVENTIONS.md) §10.
- **Data stores** — **[decided 2026-07-08]**:
  - Relational: **PostgreSQL** for vacancies, versions, matches, CVs, run metadata —
    accessed with raw **`asyncpg`** (no ORM; schema migrations as versioned plain SQL).
  - Vectors: **Qdrant** (dedicated vector DB) — accessed with **`qdrant-client`**
    (async). Chosen over in-Postgres pgvector.
  - Documents/artifacts: filesystem under the owning service's data dir (generated
    CVs, cover letters, exports).
- **AI inference (LLM / embeddings / reranker)** — **[decided 2026-07-08; endpoints/auth &
  per-service LLM choice 2026-07-09]** hosted on **DeepInfra**, called over its **HTTP JSON
  API** (HTTP POST, `Content-Type: application/json`) with **raw `aiohttp`** — **no `openai`
  SDK**. Endpoint = `https://api.deepinfra.com/v1/inference/<provider>/<model>`; auth is
  `Authorization: Bearer <token>`, the key a **per-service** host secret (one key per
  service, valid for any model; provider configurable). Each model's request/response is
  pinned by an explicit input/output JSON schema under
  [`deepinfra-schemas/`](deepinfra-schemas/). Roles:
  - **LLM** (normalization + application drafting): a service that needs an LLM may use
    **any** of `Qwen/Qwen3.6-35B-A3B`, `deepseek-ai/DeepSeek-V4-Flash`,
    `deepseek-ai/DeepSeek-V4-Pro` — per-service selection strategy TBD.
  - **Embeddings** (→ Qdrant): `Qwen/Qwen3-Embedding-8B`.
  - **Reranker** (RAG match ranking): `Qwen/Qwen3-Reranker-8B`.
  Never hard-code keys; load from host config/secrets. (Supersedes the earlier
  Anthropic-Claude default for the app's own LLM use.)
- **Secrets & config** — per the config contract in [`CONTRACTS.md`](CONTRACTS.md);
  secrets live only on the host, never in git.
- **Observability** — structured logs to stdout → journald; `/health` and
  `/version` on every HTTP service (see contracts).

## Open decisions (to resolve before implementation)

- [x] Python version baseline **3.12+** — decided 2026-07-08 (with the service template).
- [x] Backend HTTP framework **`aiohttp`** — decided 2026-07-08; it backs the shared
      runtime's `/health` + `/version` surface. Services may add routes on it.
- [x] Inter-service comms **governed by versioned contract-services** (queue-broker /
      http-api / websocket-api) vendored into consumers with a compatibility check —
      decided 2026-07-07 (rule 10).
- [x] Concrete broker behind `contract-queue-broker` = **RabbitMQ** (client `aio-pika`;
      single vhost `jobsearcher`, minimal authz — rule 13) — decided 2026-07-08.
- [x] Vector store = **Qdrant** (dedicated; client `qdrant-client`) — decided 2026-07-08.
- [x] AI inference provider = **DeepInfra** (HTTP JSON API via raw `aiohttp`, no SDK) — embeddings
      `Qwen/Qwen3-Embedding-8B`, reranker `Qwen/Qwen3-Reranker-8B`, LLM candidates
      `Qwen/Qwen3.6-35B-A3B` / `deepseek-ai/DeepSeek-V4-Flash|Pro` (final LLM TBD) —
      decided 2026-07-08.
- [x] Shared-library approach — the **`jobsearcher_service`** base package in
      `template-service-boilerplate/`, installed into each service's venv; decided
      2026-07-08. (Inter-service *protocol* sharing remains the contract-services.)
- [ ] Whether `orchestrator` and `rag-store` are standalone services or folded in.
- [ ] Static frontend serving (served by `admin-api` vs nginx vs a static server).
- [x] Service template mechanism = **both** (shared base package + copy-scaffold) in
      **`template-service-boilerplate/`** — built 2026-07-08 (rule 12).
