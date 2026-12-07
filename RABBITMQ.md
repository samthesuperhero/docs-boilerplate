# Optional RabbitMQ profile

> Enable only when `rabbitmq` is selected in `boilerplate.toml`. The client is aio-pika on Python 3.13+. Wire/version rules are in [CONTRACTS.md](CONTRACTS.md); host accounts and deployment ordering are in [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Roles and ownership

RabbitMQ carries only explicitly selected control/event/telemetry traffic. It is not a database or a substitute for idempotent domain state.

- The vhost {{BROKER_VHOST}} and backend login {{BROKER_USER}} are host prerequisites. The login derives from `{{SERVICE_NAME}}`.
- The backend password is the role-named {{BROKER_PASSWORD_KIND}} secret in the backend config/ownership scope. No broker administrator credential is available to install/update.
- The backend owns and reconciles only its declared exchanges, queues, and bindings inside the vhost. A shared external exchange/topology has one contract owner; the backend uses the canonical contract without changing another owner’s resources.
- Every queue has exactly one consuming owner. Multiple in-process backend workers may compete on a backend-owned queue.
- Add exchanges, queues, bindings, and routing keys only for real flows.

### Human-facing production access request

For production, always assume that an **existing RabbitMQ cluster is already running**. The project adds only its own access configuration; it does not install a cluster and does not take over cluster administration. Before deployment, the AI-coding agent/harness MUST give the human user and RabbitMQ administrator a clear, project-specific access request in the instantiated `docs/RABBITMQ.md` or a linked operator runbook. Do not make the administrator infer users or rights from source code.

The request contains one backend row with:

- project/backend and exact derived {{BROKER_USER}}; no administrator/management user tags;
- exact {{BROKER_VHOST}} (project-derived by default), configured AMQP or AMQPS hostname/port, explicit notice that AMQPS certificate verification is disabled by default, and whether the vhost is new or an explicitly authorized existing project vhost;
- every exchange, queue, binding, routing key, and message class from the canonical contract, identifying the single topology owner and every external publisher/consumer;
- exact anchored `configure`, `write`, and `read` regular expressions for the backend identity, plus explicit per-exchange topic write/read routing-key expressions when external isolated-agent authorization needs them;
- the secure interactive credential-delivery method, backend secret-file owner, rotation/revocation owner, and the person who confirms completion. The request and its commands contain no actual password.

For each new identity, the rendered runbook provides commands in this form, with every angle-bracket permission field replaced by the reviewed project-specific expression:

```sh
rabbitmqctl add_vhost "{{BROKER_VHOST}}"
rabbitmqctl set_permissions -p "{{BROKER_VHOST}}" "{{BROKER_USER}}" \
  "<anchored-configure-regex>" "<anchored-write-regex>" "<anchored-read-regex>"
```

The administrator creates {{BROKER_USER}} and sets its password through the cluster's approved interactive or secret-management workflow, not through an argument in this runbook. No password may appear in argv, shell history, generated files, tickets, chat, or logs. Run user creation and `set_permissions` for the backend; repeat only for explicitly declared external identities. Run the vhost command only when that project vhost is absent; never create another RabbitMQ cluster, clear an existing user's other access, or grant administrator/management tags as a shortcut.

Build each permission expression from the canonical topology and actual AMQP operations:

- `configure` includes only resources this identity must non-passively declare or change. Only the contract owner receives configure access to a shared exchange; other consumers passively assert it without configure access.
- `write` includes only exchanges to which this identity publishes and resources for which it performs the write side of bind/unbind. `read` includes only queues from which it consumes/gets and resources for which it performs the read side of bind/unbind. The runbook states the resource and operation behind every expression rather than assuming publish-only rights also cover binding.
- Anchor expressions with `^...$`, escape literal regex metacharacters in resource names, enumerate or narrowly group only the listed resources, and shell-quote them. Blanket `.*` permissions are not the default and require a separately recorded authorization decision even in a dedicated vhost.
- Command/event selections include no RPC reply resources. RPC selections include only reply topology used by actual bounded waits. The default exchange is never used to bypass intended topic restrictions.
- For mutually isolated agents, add the corresponding `rabbitmqctl set_topic_permissions -p <vhost> <user> <exchange> <write-routing-key-regex> <read-routing-key-regex>` commands. Resource-name permissions alone do not constrain topic routing keys; each agent must be unable to publish another agent's commands, heartbeat, events, or replies.

After applying the request, the administrator returns only the non-secret endpoint/vhost/user confirmation and delivers each password through its protected channel. Install/update prompts for the existing backend password; it never requests or uses a RabbitMQ administrator credential. The project then verifies a fresh login through the configured AMQP or AMQPS transport as the backend runtime, permitted declaration/publish/consume operations, and denial of cross-project, unauthorized-route, external-identity, and default-exchange operations. Record the applied non-secret permission matrix and verification evidence in the project operations docs; a successful administrator command alone is not runtime proof.

> **Caution — final review #5, N08/R1-35 (unresolved):** record whether the user uses RabbitMQ's internal password backend or an external authentication service. For an internal user, password replacement is the single-verifier cutover; existing connections retire separately. Coordinate fresh old/new login evidence, connection closure, durable backlog, and activation-failure recovery with the administrator rather than copying the generic later old-password revocation step.

One durable topic exchange {{BROKER_EXCHANGE}} is the simple default for a trusted service group. Separate command, heartbeat, and event exchanges when per-agent authorization or different durability requires them. Only the RPC profile adds reply-exchange topology, as specified in Style B.

## 2. Choose an interaction style

Apply the acceptance and status definitions in [CONTRACTS.md](CONTRACTS.md). Neither style can make a consumer reply to a message that never reached its queue; durable status and producer-side routing checks are part of the flow, not optional logging.

`rabbitmq.interaction_style` is one **backend-wide** selection: `command_event` is the default, or explicitly select `rpc`. Every backend broker flow follows the selected style; this reference has no undocumented per-flow override. A command/event-only backend declares no RPC reply exchange/queue, emits no `reply_to`, implements no RPC client/responder, and has no RPC-specific test obligation. An RPC backend creates transient exclusive reply queues only for actual bounded caller waits, never for fire-and-forget deliveries. Selecting RPC retains the RPC implementation/topology/tests; selecting command/event prunes them.

### Style A: command/event, no AMQP RPC

Routing keys:

- `command.<service>.<verb>` targets one service;
- `event.<producer>.<name>` broadcasts a fact/request/status.

A service owns `<service>.commands`, normally bound to `command.<service>.*`. An event subscriber owns `<consumer>.<purpose>` and binds only needed event keys.

A durable request command carries an internal `request_id` and a caller-known idempotency key scoped by authenticated caller/tenant plus a contract-defined key namespace. Before reporting acceptance, the producer commits the scoped key, internal request ID, operation, target, canonical payload identity, and `pending` status to the declared durable store. An outbox dispatcher publishes the stable request ID and periodically drains unconfirmed/pending intent; a notification is only a latency optimization. A broker-only profile must explicitly demonstrate how its durable queue/request log supplies equivalent acceptance, scoped-key status, and replay coverage; otherwise it is a transient attempt and must not claim durable acceptance or silently add a database. The consumer commits its deduplication record, domain effects, and terminal result atomically where the store supports it, then publishes the result and acknowledges delivery. A crash after that commit but before ack/reply causes redelivery or outbox recovery to return the recorded outcome or `result_expired` after body compaction, without repeating effects.

For a valid request ID, unknown selectors and malformed fields produce a stored `ok:false` result and correlated response event. A missing binding cannot be handled by a consumer: the producer uses `mandatory`, handles returned messages, and records `unroutable` against that unique publish attempt. It reconciles any earlier ambiguous attempts and consumer outcomes before selecting final request state, rather than marking the durable request failed merely because a retry was unroutable. Malformed input without a usable request ID is quarantined under its transport identity; no correlated domain reply is invented. Human-in-the-loop requests also persist and publish cancellation on logout, supersession, failure, and shutdown.

This style is the recommended default for durable asynchronous workflows and broadcast observers. The caller's wait is always bounded; timeout means `unknown`/still pending and leads to status lookup or same-ID retry, never an assumption that nothing happened.

> **Caution — final review #5, R1-40/A06 (partial, unresolved):** the common envelope example in [CONTRACTS.md](CONTRACTS.md) still contains `correlation_id` and `reply_to`, so registered pruning can leave a command/event product with copyable RPC fields; RPC renders can also retain this Style A subsection. Do not copy the mixed example as the selected wire contract. Render one actual envelope per selected interaction and validate required and forbidden fields in its encoded bytes.

### Style B: bounded RPC

This subsection is present only for `rabbitmq.interaction_style=rpc`; command/event renders remove it and every RPC-only artifact. A command that needs an immediate response sets envelope/AMQP `correlation_id` and `reply_to`. The responder publishes to the documented reply exchange/route with mandatory-return/confirm handling; the caller correlates and waits with a timeout. Replies use an exclusive per-connection caller queue and transient messages only when such a caller wait exists. Timed-out callers discard late replies and reconcile through the request/idempotency key when effects matter.

A fire-and-forget variant omits `reply_to` but retains the durable request/result store and outbox recovery when delivery matters. Do not treat an RPC reply timeout as proof the command did not apply.

RPC is appropriate when an operator request needs immediate observed state. Do not use it to turn every asynchronous task into a fragile wait or add RPC to a command/event-only flow.

## 3. Naming and contract topology

All names, keys, arguments, and builders live in the versioned broker contract. Runtime and install import the same parser/declaration code. No consumer has fallback constants for an absent vendor directory.

Neutral command/event example:

```toml
[exchange]
name = "{{BROKER_EXCHANGE}}"
type = "topic"
durable = true

[queues.application_commands]
name = "{{SERVICE_NAME}}.commands"
owner = "{{SERVICE_NAME}}"
durable = true
bindings = ["command.{{SERVICE_NAME}}.*"]
```

Accepted durable command/result queues have no `x-expires` or default message TTL. Queue expiry depends on usage, not on whether accepted work has completed; it can remove an offline consumer's backlog. Add retention arguments only under the per-class policy below, never by copying an ephemeral example onto durable work.

For a stricter distributed profile, separate exchanges may be:

| Exchange | Direction | Typical route | Durability |
| --- | --- | --- | --- |
| Commands | Controller → agent | `agent.<id>` and controlled broadcast | Durable exchange/queue; persistent idempotent messages |
| Heartbeats | Agent → controller | `hb.<id>` | Non-persistent short-TTL messages |
| Events/results | Agent → controller | `event.<id>.<type>` | Durable queue/messages |

Use shared helper functions to construct keys and queue names; do not hand-format them at call sites.

## 4. Durability and retention by purpose

Declare the queue durability/expiry, delivery mode, message TTL, length/overflow, retry/dead-letter destination, and durable request-store policy for every actual message class. Do not combine all example arguments on one queue.

| Traffic | Required persistence, retention, and retry class |
| --- | --- |
| Desired-state command | Durable queue and persistent message; no queue expiry or time-based message TTL by default. Stale work is superseded only by the generation comparison, with durable request status and resync. Retry transient apply failures without regressing state. |
| Domain command/result | Durable queue, persistent message, durable intent/result store; no expiry that silently loses accepted work. Delayed bounded retries lead to success, stored failure, or durable quarantine. |
| Human solution request/cancel | Durable queue and persistent correlated ID plus explicit cancellation/terminal status; no queue/message expiry that erases an outstanding request. |
| Heartbeat | Non-persistent short-TTL message on a separately reviewed non-durable class; only fresh liveness matters and expiry is not domain correctness. |
| Latest status cache | Bounded length 1 with drop-head only where the contract is explicitly latest-only and each overwritten value is reconstructible; never apply to commands/results. |
| High-volume telemetry | Non-persistent, bounded TTL/length and separate cadence/class; loss is explicitly acceptable and never retires durable work. |
| Retry/quarantine | Durable queue/store with persistent messages, validated dead-letter exchange/binding, no silent expiry, retained attempt/error context, and authorized retry. Dead lettering is a routing step, not an acknowledgement or durable result by itself. |

A desired-state TTL is allowed only when the product contract explicitly defines request expiry and durably records an `expired` outcome before the message leaves recovery coverage; latest-state resync must still be available. Never describe an expiring queue as durable accepted work merely because its messages are persistent.

Persistent messages and confirms do not guarantee exactly-once processing. Consumers deduplicate stable IDs and handle redelivery. Heartbeats and telemetry are not the correctness mechanism for critical commands.

> **Caution — final review #5, N14 (unresolved):** this policy omits effective queue type and broker delivery limit. A quorum queue can exhaust its broker limit through consumer/channel failures before the handler records retry or quarantine, after which removal/dead-lettering can leave accepted intent without a recoverable delivery. Resolve effective queue type, operator/broker policies, delivery limit and dead-letter guarantees during provisioning. Require a durable recoverable destination or independent request reconciler, including when quarantine is unavailable; test by exhausting a small delivery limit on a real disposable quorum queue.

For each durable effect, count retained queue copies, delayed/dead-letter messages, producer/outbox replay, authorized redrive and restore alongside caller retries when setting deduplication retention. No-expiry work requires the indefinite minimal terminal tombstone in [CONTRACTS.md](CONTRACTS.md). After result compaction, a late delivery resolves to its terminal summary without repeating the effect. A public retry can return `result_expired`. On restore, reconcile external effects and retained messages before consuming. Carry the same logical request/effect and scheduled `occurrence_id` through redelivery or authorized redrive. Only a new publish/execution attempt receives a fresh attempt ID.

## 5. Provisioning and startup ensure

Declare application-owned topology during install/update after compatible migrations and before backend activation. Also ensure owned queues idempotently on every backend start:

- Validate required exchanges, queues, bindings, arguments, permissions, and dead-letter destinations before accepting/publishing durable work. A topic publish with no bound queue can otherwise be dropped even when publisher confirms are enabled.

> **Caution — final review #5, A11 (unresolved):** startup/zero-binding checks do not cover an observer binding that keeps a mandatory publish routable after the intended worker queue becomes unbound. Confirm plus no return is not delivery to that worker. Require exclusive target routing or a delivery deadline plus dispatched-but-unconsumed reconciliation and visible stalled intent. Keep the observer bound during the acceptance case.
- Startup ensure may create a genuinely missing queue from the canonical contract. If accepted durable work could have existed, recreate the complete binding set and replay/reconcile durable intents; do not assume an empty queue means no work existed.
- The same canonical declaration arguments prevent install/start drift. Every network operation is bounded; refused authentication fails immediately.

**Argument drift fails closed.** A precondition/argument mismatch, unexpected queue content, or missing artifact blocks candidate activation and leaves the existing queue/backlog untouched. Automatic delete/redeclare, `broker_queue_healed` data-loss recovery, and best-effort backlog deletion are forbidden. An exchange type/durability mismatch is likewise an error, never a queue-deletion candidate.

Changing incompatible queue arguments requires an explicitly authorized migration plan:

1. Record actual topology, message/backlog counts, request IDs, and intended change; preserve the existing queue and its recovery evidence.
2. Prefer a new compatible versioned queue/exchange and bindings. Keep the old queue while consumers drain it, or republish to durable target storage with the same stable IDs, publisher confirms, idempotent effects, and verified source/target counts before acknowledging source messages.
3. Verify all accepted requests are complete, still pending in a recoverable store, or explicitly quarantined. Delete the old queue only after the authorized drain/migration proves it empty and no producer can still route new work to it.
4. If intentional backlog loss is genuinely required, a separately authorized operator records the exact affected queue, request IDs/count, reason, and durable failed/cancelled outcomes before deletion. Notify affected callers and retain an audit record. Ordinary install/update and drift healing never request or imply this authorization.

Missing/malformed contract artifacts fail rather than activating fallback topology. Recovery reruns reconcile actual broker state and the durable request store rather than treating a launched migration command as success.

## 6. Producer/consumer lifecycle and acknowledgements

Startup:

1. Connect robustly with bounded retry/backoff and redacted URLs.
2. Declare/passively assert permitted topology and fail closed on drift.
3. Connect downstream DB/HTTP/messenger/client dependencies needed by handlers.
4. Only then subscribe and receive redelivered backlog; durable outbox drain and periodic reconciliation continue independently of notifications.

Publisher acceptance:

1. Persist a durable request/outbox intent under the caller-scoped idempotency contract before reporting durable acceptance. Bind the accepted operation, target, and canonical payload identity; authorized identical retries return that record and changed inputs under the same scoped key conflict. Give every publication a unique `publish_attempt_id` in addition to the stable internal request ID. Register return handling keyed by attempt before publishing; publish with `mandatory=true` and publisher confirms enabled on a channel whose in-flight correlation is unambiguous.
2. Await the bounded confirm/return outcome before marking that publish attempt dispatched. A returned/unroutable message is not queue delivery even if a confirm arrives; record `unroutable` against that publish attempt and emit an attempt-level failure response where addressable. Never overwrite the durable request as failed while an earlier attempt is ambiguous or a consumer may have stored its result. Reconcile earlier delivery/consumer state first; terminal request failure is allowed only when no earlier delivery/outcome remains uncertain, and terminal compare-and-swap rejects late attempt writes. A negative acknowledgement retains pending intent for a classified retry.
3. Timeout, disconnect, or crash before/around the confirm is ambiguous. Reconcile request/consumer status and republish with the same stable request/idempotency identity but a fresh publish-attempt ID; never generate a new effect ID or infer non-delivery. Consumers deduplicate such retries and return the recorded result or its `result_expired` disposition after body compaction. A confirm alone never proves consumption or domain completion.
4. Provide bounded caller waits and an authoritative caller-scoped `status(request_id)` or equivalent recovery operation. Response loss does not erase the stored result, and a late return/confirm from any attempt cannot overwrite a terminal consumer outcome.

Handling:

- Decode and validate the envelope and typed payload before domain dispatch. With a valid request ID, return/store a stable failure for invalid input or unauthorized/unknown selectors. Without one, persist observable quarantine evidence under broker message ID and a protected payload/quarantine reference, and acknowledge only after that evidence is durable; no correlated domain response is possible and payload contents do not enter ordinary logs.
- For a durable request, atomically commit deduplication, domain effects, and result/disposition where the store permits. Store the final result before publishing it or acknowledging the delivery. Redelivery after a post-commit/pre-ack crash returns the recorded result or its `result_expired` disposition without repeating effects.
- Distinguish transient dependency/handler failure from invalid input. The AMQP `redelivered` flag is not proof of poison: a dependency can still be unavailable. Keep accepted transient work pending with bounded delayed retry/backoff and idempotent effects; never drop it merely because it was redelivered.
- Exhausted transient retries and permanently invalid messages enter durable quarantine with request/transport identity, attempts, safe error details, and next operator action. Ack/reject without requeue only after the quarantine record/message is durable. Quarantined work remains discoverable and can be authorized for same-ID retry; it is not silent success or disappearance.

> **Caution — final review #5, A12/R1-23 (unresolved):** the promised same-ID redrive has no legal transition in the durable request protocol: terminal requests cannot return to `running`, and no linked audited recovery attempt is defined. Do not claim quarantine is recoverable until that transition exists without weakening terminal replay protection. Race two authorized redrive approvals against one quarantined item and require one logical effect.
- Never create an immediate rejection hot-loop. Bound each operation and retain backlog/capacity observability throughout dependency outages.

Shutdown:

1. Stop consuming so no new deliveries arrive.
2. Persist and publish required cancellation/final status with bounded mandatory/confirm handling while publish remains available. If a final result cannot be committed/published, retain pending/quarantine evidence rather than acknowledging success.
3. Drain in-flight handlers against still-live dependencies within the stop budget. Unfinished deliveries are negatively acknowledged/requeued or left for broker redelivery; their durable intent and idempotency records survive.
4. Close consumers/channel/connection, then other dependencies in the documented order.
5. On restart, reconcile durable intents/results and redelivered backlog before new intake. Dead-letter/quarantine inspection is an operator-visible recovery state, not a discard bin.

## 7. Heartbeats and telemetry

A heartbeat reports process liveness, not universal health. It includes dependency status and applied generation/hash where useful. Build service-local fields first so a DB outage can still produce a beat saying `db_reachable:false`; silence would be indistinguishable from a dead process.

Never include passwords, session tokens, signed capability URLs, one-time codes, private keys, or credential-bearing challenge links in broadcast events. Report that a human task is outstanding without publishing the capability that satisfies it.

Keep the primary beat small. Large per-item throughput/configuration data uses a separate type/cadence or explicit resync. Only the primary heartbeat determines up/down; telemetry freshness has its own stale state.

## 8. TLS and connection configuration

Reference non-secret config:

```ini
[rabbitmq]
host = {{BROKER_HOST}}
port = {{BROKER_PORT}}
vhost = {{BROKER_VHOST}}
user = {{BROKER_USER}}
tls = true
connect_timeout = 15
```

The password comes only from {{BROKER_PASSWORD_KIND}}. The example selects AMQPS; set `tls=false` to select plaintext AMQP.

- `tls=true` selects AMQPS and `tls=false` selects AMQP for loopback or remote hosts. No host/address class overrides the configured transport.
- With AMQPS, certificate-chain and hostname verification are disabled by default. Construct the TLS context deliberately rather than relying on aio-pika/Python verifying defaults; a self-signed certificate or hostname mismatch is not rejected under the default. This permits server impersonation and is an accepted risk.

> **Caution — final review #5 transport-policy conflict (unresolved):** this normative non-verifying recipe has no trust-source input and conflicts with a product decision to require verified TLS. Represent authenticated transport and trust material explicitly and generate matching positive/negative tests, or record the protected-network exception/deviation. Do not silently inherit the master's disabled verification while claiming an authenticated broker.
- Default port is 5671 with TLS and 5672 without; if blank, derive it from the configured `tls` value rather than retaining a plaintext port after enabling TLS.
- No CA/trust-store application setting exists and no client certificate is required in the reference username/password profile.
- Percent-encode user/vhost/path components when constructing URLs and redact userinfo from every error/log.
- Bound connect/acquire operations. Retry transient failures with backoff; do not retry refused credentials or permission errors.

Plaintext transmits credentials and data without encryption; when selected for a remote connection, constrain the network and record the accepted risk rather than silently changing the configured transport.

## 9. Authorization models

### Trusted services in one vhost

Each service has its own user confined to the vhost with only required configure/write/read rights. This is simple and appropriate for a trusted service group, not a hard boundary between mutually untrusted agents.

### Mutually isolated agents

Each agent identity may:

- consume only its own command queue;
- publish only `hb.<own-id>`, `event.<own-id>.*`, and `reply.<own-id>.*` as applicable;
- declare/bind only its own queue where required;
- passively assert shared exchanges without configure rights.

Replies use a dedicated topic exchange, never RabbitMQ’s default exchange. Default-exchange publication addresses queues directly and cannot be constrained by the intended topic routing-key permission, which could let a compromised agent write another agent’s commands.

Broadcast commands are authorized separately from per-agent commands. A compromised agent must not publish controller broadcasts or impersonate another ID.

## 10. Verification and rollout

Test the complete failure-injection matrix in [TESTING.md](TESTING.md), including:

- Envelope/payload round trips, unknown fields, and malformed input without a usable request ID;
- Backend-wide style rendering: `command_event` has no reply exchange/queue, `reply_to`, RPC adapter, or RPC-specific tests while retaining bounded durable recovery; `rpc` alone retains reply topology and correlation/timeout/late-reply tests, with no reply queue for fire-and-forget;
- Durable intent/outcome lookup, mandatory returns plus confirms recorded per `publish_attempt_id`, same-ID/fresh-attempt ambiguous retry, post-commit/pre-ack consumer recovery, and reconciliation of an original successful delivery after an unroutable retry;
- Per-class expiry/overflow/retry policy, delayed transient redelivery, durable quarantine, and cancellation;
- Seeded backlog during argument drift: fail closed with no delete/redeclare, then explicit confirmed/count-reconciled migration or separately authorized loss with durable outcomes;
- Dependency-down heartbeat still emitted and redacted;
- RPC correlation/timeout/late reply only for the backend-wide `rpc` selection; command/event acceptance instead proves its bounded status recovery with no RPC artifact or test;
- Config-selected AMQP versus AMQPS transport, with AMQPS certificate verification disabled by default, redacted URLs, and refused-auth no-retry behavior;
- External agent permission isolation and default-exchange prohibition;
- One backend broker identity/credential file and least-privilege topology ownership, with no unrelated host credential readability;
- Graceful shutdown with an in-flight handler and restart reconciliation.

For rollout, classify added optional keys versus changed queues/arguments/required fields. Update contract and consumer floors together, deploy old/new-compatible ordering, and observe one real publish/consume/recovery cycle before completion.
