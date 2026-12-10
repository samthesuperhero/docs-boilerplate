# contract-queue-broker

The single source of truth for the jobsearcher **RabbitMQ topology** — exchange, queues,
bindings, routing keys, and the message envelope (CLAUDE.md rules 10 & 13). This is a
**definition-only contract-service**: no systemd unit, no OS user, no running process. It
is versioned (`VERSION`, SemVer) and vendored into consumers at deploy time.

## How consumers use it

A consuming service declares it in `contracts.toml`:

```toml
[contract-queue-broker]
version = "^0.2"
target  = "vendor/contracts/queue-broker"
```

`install.py`/`update.py` verify this directory's `VERSION` satisfies the constraint, then
copy the whole directory into `target` (gitignored, never committed). At runtime the
service reads `topology.toml` from the vendored copy.

## Topology

Machine-readable definition lives in [`topology.toml`](topology.toml).

- **vhost:** `jobsearcher` (single vhost; each service has one user with full permissions
  within it — rule 13).
- **exchange:** `jobsearcher`, type `topic`, durable.
- **envelope:** every body is JSON `{type, id, ts, payload}` — `type` echoes the routing
  key, `id` is a unique message id, `ts` is an ISO-8601 UTC timestamp, `payload` is the
  type-specific body.

### Routing keys

| Kind | Routing key | Bound queue | Payload |
| --- | --- | --- | --- |
| command | `command.hh.login` | `hh.commands` | `{profile}` — start login for that account |
| command | `command.hh.submit_code` | `hh.commands` | `{profile, code, kind?, request_id?}` — deliver an OTP code |
| command | `command.hh.captcha_solution` | `hh.commands` | `{profile, text?, request_id?}` — deciphered captcha text (hh submits it); `text` absent = solved externally |
| command | `command.hh.logout` | `hh.commands` | `{profile}` — log out, clear that account's token |
| command | `command.hh.get_resumes` | `hh.commands` | `{profile, request_id?}` — list the account's resumes |
| command | `command.hh.get_experience` | `hh.commands` | `{profile, scope, resume_id?, request_id?}` — list experience, filtered by CV linkage |
| command | `command.hh.search_start` | `hh.commands` | `{}` — resume the managed vacancy search (no `profile`; service-wide) |
| command | `command.hh.search_stop` | `hh.commands` | `{}` — pause the managed vacancy search |
| command | `command.hh.search_now` | `hh.commands` | `{}` — run one immediate vacancy search |
| event | `event.hh.solution_required` | `telegram-bot.solutions` | `{profile, kind, context, request_id}` — hh needs a captcha/OTP solved; for `kind:"captcha"` the `context` carries the challenge **image** (`{image_b64, image_media_type}`), never an hh.ru link |
| event | `event.hh.solution_cancelled` | `telegram-bot.solutions` | `{profile, request_id, reason?}` — a pending solution is no longer needed |
| event | `event.hh.login_failed` | `telegram-bot.replies` | `{profile, reason, detail?, attempts?}` — a login attempt ended with no session |
| event | `event.hh.resumes` | `telegram-bot.replies` | `{profile, request_id?, ok, resumes[], error?}` — response to `get_resumes` |
| event | `event.hh.experience` | `telegram-bot.replies` | `{profile, request_id?, ok, scope, resume_id?, records[], error?}` — response to `get_experience` |
| event | `event.hh.heartbeat` | `telegram-bot.status` | full service + per-profile status, every `[heartbeat] interval`s (queue keeps only the latest) |

**Conventions.**
- `command.<service>.<verb>` is service-directed (a service binds a durable queue for the
  commands it consumes); `event.<service>.<name>` is broadcast (published fire-and-forget).
  Add a queue/routing key only when a real flow needs it.
- **Queue name** = `<consumer-service>.<class>` (`hh.commands`, `telegram-bot.solutions`); a queue
  is owned by exactly one service, the one that consumes it (`owner`).
- **No AMQP RPC.** A query command (`get_resumes`, `get_experience`) carries an optional
  caller `request_id`; the matching response event (`resumes`, `experience`) echoes it so the
  caller correlates. The solver flow uses the same `request_id` to tie an answer to its request.
- **Queue TTL.** Every queue carries a 30-day `x-expires` (in `[queues.<id>].arguments`): a
  queue left unused for a month — a decommissioned or renamed service — is auto-deleted by the
  broker, so the topology never accumulates dead queues (rule 13).
- **Idempotent startup ensure.** A service declares its owned queues idempotently at install
  *and* on every start (`jobsearcher_service.brokerprovision.ensure_topology`), so a queue always
  exists before a publish and a stale queue whose arguments drifted is healed (delete +
  redeclare, logged — its contents go with it). Declaring an unchanged queue is a no-op. Only
  the queue that actually failed is deleted, and an *exchange* mismatch is an error rather than
  a heal. Consumers read all of it from the vendored copy of this file and mirror none of it,
  so install and every start declare the same arguments by construction.

### The hh ↔ telegram-bot solver flow

hh's login is passwordless email-OTP and can hit an image captcha. When it needs a human,
hh publishes `event.hh.solution_required {profile, kind, context, request_id}` and parks.
**`telegram-bot`** (the Telegram-bot solver) owns `telegram-bot.solutions`, bound to
`event.*.solution_required` / `event.*.solution_cancelled` — so it solves for *any* service,
deriving the reply-target from the routing key. It fronts the owner over Telegram, then replies
on hh's command plane: `command.hh.submit_code {profile, code, request_id}` (email/SMS OTP) or
`command.hh.captcha_solution {profile, text, request_id}` (captcha).

**The captcha image travels in the event, not as a link.** For `kind:"captcha"`, hh fetches the
challenge image *itself* and embeds it in `context` as `{image_b64, image_media_type}` (or
`{image_error}` if hh could not fetch it — HH fronts this flow with DDoS-Guard, so it is
best-effort), **never** a `captcha_url`. So the solver's user never opens an hh.ru captcha
resource from their own device — they read the image telegram-bot shows and return the deciphered
`text`, which hh submits to HH. A `captcha_solution` with no `text` keeps the legacy "solved
externally, just resume" meaning.

If the request lapses, hh publishes `event.hh.solution_cancelled {profile, request_id, reason}`
so telegram-bot drops the pending prompt. Every way a parked request can stop mattering says so:
`logout`, a login that gave up, and `shutdown` — hh stops *consuming* before it drains precisely
so the last of those still has a live channel to publish on.
`solution_required` and `login_failed` stay distinct: the first means *a human is being asked and
the login is parked*, the second means *the attempt is over*.

**telegram-bot owns three queues** (all `owner = "telegram-bot"`, auto-declared by its
install/every-start from this contract): `telegram-bot.solutions` (the solver asks, any service),
`telegram-bot.status` (hh's heartbeat, capped at the latest beat via `x-max-length = 1` +
`x-overflow = "drop-head"` so `/status` never drains a backlog), and `telegram-bot.replies` (the
`get_resumes`/`get_experience` responses it correlates by `request_id`, plus `login_failed`). The
status/replies bindings name `event.hh.*` specifically because only hh emits them today.

## Compatibility & versioning

SemVer. Under `0.y` the **minor** is the breaking axis (per `docs/CONTRACTS.md` §0): adding
a routing key or an optional payload field is a PATCH; renaming/removing a key, changing a
queue/binding **or a queue's arguments**, adding a **required** payload field, or changing the
envelope is a breaking MINOR bump. Consumers pin with a SemVer caret (e.g. `^0.3`).

`0.3.0 → 0.3.1` adds hh's service-wide search-control commands `command.hh.search_start` /
`search_stop` / `search_now` (the broker-managed vacancy search). They carry no `profile` and
reuse the existing `command.hh.*` binding — no new queue, binding, or payload change — so it is an
additive PATCH; consumers keep their `^0.3` caret.

`0.2.x → 0.3.0` adds the two new telegram-bot-owned queues `telegram-bot.status` and
`telegram-bot.replies` (bound to hh's `heartbeat` / `resumes` / `experience` / `login_failed`
broadcasts). It touches no existing queue, binding, routing key, or payload, so it is
non-breaking for hh — but a new queue is a topology change, so it is a MINOR bump under `0.y`
and consumers move their caret to `^0.3`.

`0.1.x → 0.2.0` is breaking: hh commands gained a required `profile` (multi-account), the
`hh.commands` queue gained `x-expires`, and hh's events gained `profile` — plus the additive
`get_resumes`/`get_experience` commands, the `resumes`/`experience`/`heartbeat`/
`solution_cancelled` events, and the `telegram-bot.solutions` queue.
