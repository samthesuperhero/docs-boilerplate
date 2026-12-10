# vpsfleet — Architecture

AmneziaWG VPN **config fleet management**: a central manager (web UI + backend)
administers the **amneziawg-go configuration** of a fleet of **independent** nodes, and
monitors them via frequent heartbeats. Each node runs amneziawg-go as a server for its own
AmneziaWG clients. The manager reaches nodes over a RabbitMQ broker, so nodes behind
NAT/firewalls need no inbound reachability.

> Status: design draft. Open decisions are tagged **[OPEN]** and collected in
> [§10 Open decisions](#10-open-decisions). Nothing here is built yet.

## 0. Scope & non-goals

**In scope**
- Managing each node's **amneziawg-go config**: server interface settings + obfuscation params.
- **Peer management** in the config: **create**, **remove**, and **recreate** peer entries.
  Peers are modeled as managed objects (see [§5](#5-node--config-model)).
- Distributing config to nodes and having the daemon **apply it by writing the file and
  restarting amneziawg-go**.
- **1-second heartbeats** from each node carrying condensed system/service health.

**Out of scope** (explicitly)
- **Node-to-node anything** — no meshes, no inter-node tunnels, **zero** communication
  between nodes. Each node's peers are its own; peers are never shared across nodes.
- The VPN **data plane** itself (node ↔ its clients) — it just runs; we only configure it.

> Peer mechanics are **node-side**: the daemon generates each peer's keys, allocates a
> single `/32`, and **emits the client `.conf`** for operator delivery. See
> [§5](#5-node--config-model).

---

## 1. Components

| Service | Path | Runtime | Host | Role |
|---|---|---|---|---|
| Manager frontend | `fl-manage-front/` | Static HTML/CSS/JS | Managing server | Operator UI |
| Manager backend | `fl-manage-back/` | Python asyncio, systemd | Managing server | API, state, config store, heartbeat sink |
| Node daemon | `fl-node-daemon/` | Python asyncio, systemd | Each node | Apply config, restart awg-go, heartbeat, own the mtproto ledger |
| MTProto proxy | (vendored upstream) | [alexbers/mtprotoproxy](https://github.com/alexbers/mtprotoproxy), systemd | Nodes that opt in | Serve the SECOND per-peer service (§5.1) |
| RabbitMQ | (broker) | RabbitMQ server | Managing server | Control-plane message bus |

The managing server hosts the frontend, the backend, **and** RabbitMQ. A node hosts the
daemon + amneziawg-go, and — where `[mtproto] enabled` — the MTProto proxy as a third
process. The proxy is **not** a vpsfleet program: the daemon owns only its config file and
signals it (§5.1), and it runs as its own unprivileged user because, unlike amneziawg-go, it
terminates arbitrary inbound TCP.

---

## 2. Planes

- **Control plane** — config pushes and heartbeats between managing server and nodes, over
  RabbitMQ. The only thing RabbitMQ carries.
- **Data plane** — amneziawg UDP between a node and its own clients. Independent per node,
  never crosses nodes, never touches RabbitMQ or the manager. **We configure it; we don't
  touch its traffic or its peers.**

```
                          Managing server
        ┌───────────────────────────────────────────────┐
        │  fl-manage-front (static)                       │
        │        │ HTTP/WS                                │
        │  fl-manage-back  ──AMQP──►  RabbitMQ            │
        └───────────────────────────────┬────────────────┘
                                         │ AMQP/TLS  (control plane;
                                         │            outbound from nodes)
                  ┌──────────────────────┼──────────────────────┐
                  ▼                      ▼                      ▼
            ┌───────────┐          ┌───────────┐          ┌───────────┐
            │  Node A   │          │  Node B   │          │  Node C   │
            │ daemon    │          │ daemon    │          │ daemon    │
            │ awg-go    │          │ awg-go    │          │ awg-go    │
            └───────────┘          └───────────┘          └───────────┘
              ↕ awg-go's own clients (data plane — out of scope)

       Independent islands. No node ↔ node communication.
```

---

## 3. Control-plane messaging (RabbitMQ)

Library: **[aio-pika](https://aio-pika.readthedocs.io/)** (asyncio AMQP) on both sides.

### 3.1 Exchanges

| Exchange | Type | Purpose |
|---|---|---|
| `fleet.commands` | `topic` | Manager → daemon. Routing key `node.<node_id>`, plus `node.all`. |
| `fleet.heartbeat` | `topic` | Daemon → manager. Routing key `hb.<node_id>`. Transient. Carries the 1/sec `heartbeat` beat **and** the ~5 s `net.usage` throughput telemetry (§6.2); the manager dispatches by envelope `type`. |
| `fleet.events` | `topic` | Daemon → manager, occasional. `event.<node_id>.<type>` (`result`, `log`). |
| `fleet.replies` | `topic` | Daemon → manager. RPC replies, `reply.<node_id>.<corr>`. Transient. Avoids the default exchange so a node's reply write stays scoped to its own id (§7). |

### 3.2 Queues

- **Per-node command queue** `cmd.<node_id>` — durable, persistent messages, bound to
  `node.<node_id>` + `node.all`. An offline node receives its latest config push on
  reconnect. Short message **TTL** so a stale push expires; the next full push supersedes it.
- **Heartbeat queue** `hb.in` — bound to `hb.#`. Messages are **non-persistent with a short
  TTL (a few seconds)** so a restarted/late manager is not flooded with thousands of stale
  1-Hz heartbeats; only fresh liveness matters. **[OPEN]** single shared queue vs. an
  `x-recent-history`/last-value style so the manager always sees each node's latest.
- **Manager event queue** `events.in` — durable, bound to `event.#`. Command results & logs.
- **Manager RPC reply queue** — the manager's own **exclusive, per-connection** queue, bound
  to `fleet.replies` (`reply.#`). Transient; RPC replies are correlated by `correlation_id`
  and discarded if the caller has gone (a timed-out RPC needs no late reply).

### 3.3 Message envelope

JSON body, `content_type=application/json`, `message_id` (UUID), `timestamp`,
`schema_version` header. **[OPEN]** msgpack vs JSON — JSON to start.

---

## 4. Config apply model

The manager holds the **desired amneziawg-go config** for each node (server interface +
its managed peer list, §5) and pushes it; the daemon applies it. Apply = **write file + sync the
running interface**: `awg syncconf` for peer-set changes (no flap), a full `awg-quick` restart only
when the `[Interface]` block changes (mechanism below).

Two change kinds, both ending in write-file + apply:
- **Server/obfuscation settings** — declarative desired-config push, manager-authored.
- **Peer create/remove/recreate** — **node-authored commands**: the daemon generates the
  peer's keys, allocates its `/32`, and emits the client `.conf` (§5), then applies and
  reports the new peer record (and conf) back. The manager **mirrors** the resulting peer
  set rather than authoring its contents.

1. Manager stores a node's desired config with a `generation` number and a content `hash`.
2. On change, manager sends the **full desired config** to the node. An **operator-initiated
   push** (`PUT /api/nodes/{id}/config`) goes as an **RPC** (awaits a reply); the background
   **drift reconcile** (§4 self-healing) stays **fire-and-forget** to the durable queue
   (idempotent; safe to re-send).
3. Daemon compares the incoming `hash` to the currently-applied one. If unchanged → no-op.
   If changed → **write the config file and apply it** (`syncconf` for peer-only changes, restart
   for `[Interface]` changes), verify the interface comes up.
4. **Daemon replies with the post-apply `state` — re-read from the conf after the restart**
   (CONTRACTS §`server.apply`): the actual `[Interface]` config, applied `generation`/`hash`,
   and peer set as they now stand on disk. On the **RPC** path the manager mirrors that and
   **returns the node's actual config in the `PUT` response**, so the UI shows ground truth
   immediately (not the desired it sent). On the **fire-and-forget** path the same `state`
   lands on `events.in` and is mirrored there. A failed apply replies `result{ok:false}`.
   The awg-go service state continues to ride the **heartbeat** (§6.2) between pushes.
5. Manager detects **drift** (applied hash ≠ desired) and **down** (heartbeats stopped).

Self-healing: a rebooted node re-applies the latest desired config; a lost push is
recovered by the next one. No delta bookkeeping — pushes are whole-config and idempotent.

**Actual config is node-authored too — mirrored for display (decided).** Beyond the
applied `generation`/`hash`, the daemon reports its **actual `[Interface]` config** —
`ListenPort`, `Address`, client pool, `DNS`, `MTU`, the obfuscation param set, and the
server **public** key — read live from `<iface>.conf` in the `state` snapshot
(CONTRACTS §`state`). The manager **mirrors** this exactly as it mirrors the peer set:
the node is the source of truth, the store keeps the last reported snapshot, and the
**UI shows the node's *actual* config**, not the manager's desired. `desired` is retained
purely as the **edit/push vehicle** and the **drift baseline** (applied hash ≠ desired
hash) — the node card pairs the mirrored actual config with that drift flag. The manager
still never sees the private key (§5/§7).

**Full-config refresh is an explicit pull.** The 1-Hz heartbeat stays tiny (liveness +
applied `generation`/`hash` only, §6.2), so the full actual config is fetched on demand:
the frontend **re-syncs each *online* node (`node.resync` RPC) on start and on every
refresh**, and the daemon also emits an unsolicited `state` at boot. Each resync mirrors
the returned config into the store and updates the card; offline nodes keep their
last-known mirror.

**Apply mechanism (decided):** amneziawg-go is managed by the systemd template unit
`awg-quick@<iface>.service`. The daemon writes `/etc/amnezia/amneziawg/<iface>.conf`, then applies
it by the cheapest sufficient means:

- **Peer-set changes** (create / remove / recreate / enable / disable) → `awg syncconf <iface>
  <(awg-quick strip <iface>)`, which diffs the device's peer set **in place — no tunnel flap**, so
  other clients' sessions stay up. This is the common path.
- **`[Interface]` changes** (listen port, address, MTU, DNS, obfuscation params) and first
  bring-up → `systemctl restart awg-quick@<iface>`. `syncconf` can't apply the awg-quick wrapper
  settings (`Address`/`DNS`/`MTU`) or obfuscation on a live device, so these rarer ops accept a
  brief flap.

After either, the daemon verifies the interface is up (listen port matches). `amneziawg-go` is a
**userspace** implementation, so `syncconf` reaches the device through its root-owned UAPI socket
under `/var/run` rather than netlink — the daemon needs no network capability and still drops both
`CAP_NET_ADMIN` and `CAP_NET_RAW` (§6.3).

**Mass (batch) peer ops apply once (decided).** A batch command
(`peer.create_batch` / `recreate_batch` / `remove_batch` / `set_enabled_batch` /
`credential_batch`, plus the second service's `peer.mtproto_rotate_batch` /
`mtproto_refresh_batch` against the ledger instead of the conf — §5.1, CONTRACTS)
mutates the conf for **every listed peer in one
read→modify→write cycle**, then applies the amneziawg config **once** — a single
`awg syncconf`, not one per peer. It runs under the same single `_command_lock` as
every command, so the whole batch is atomic. A credential batch is pure read+render
(no device apply). Only `create_batch` allocates IPs — it does so **incrementally
against the same conf** (each `_allocate` sees the peers already added this batch, so
the `/32`s are distinct) and is **all-or-nothing**: a duplicate id or IP-pool
exhaustion raises before any write, so nothing lands. recreate keeps each `/32` and the
rest don't touch IPs, so those need no cross-peer IPAM coordination. Failure semantics
are two-tier: a **per-peer** failure (unknown peer, or a credential peer with no stored
key) is reported in the `peer.batch_result` **without failing the batch**; a
**malformed** batch (empty, duplicate ids, over `max_batch_peers`), a create batch's
allocation failure, or a **device-apply** failure fails the whole batch as
`result{ok:false}`. Batches ride the **existing** broker topology unchanged (one command
in, one reply out on `fleet.replies`) — no new exchanges/queues/permissions.

---

## 5. Node & config model

The manager stores, per node, a **structured desired config** (not an opaque blob), so the
UI can edit server settings and do peer CRUD. Rendered to an `awg0.conf` and pushed with a
`generation` + content `hash`.

- **Identity/control**: `node_id`, broker credentials, liveness (from heartbeats).
- **Server interface**: `ListenPort`, `Address`, the obfuscation param set, and the server
  key. **Key custody (decided):** the server private key is **provisioned once when amneziawg
  is installed (out of daemon scope)** — it lives on the node as `server_private.key` and in
  `[Interface] PrivateKey` of the awg conf. On each render the daemon **reuses the existing
  `[Interface] PrivateKey`**, read **statelessly** from `<iface>.conf`; it **never generates**
  the key, treats its absence as a hard error (an unprovisioned node), and never copies it
  elsewhere. The manager only ever references the **public** key (derived on demand), never
  the private key.
  **Obfuscation = node owns the set, manager owns non-secret values (decided):** the param
  **set** (`Jc/Jmin/Jmax/S1–S4/H1–H4/I1–I5`, plus AWG 3's `HeaderProtectionKey`,
  `ContentPaddingAddition`, timing ranges, and AWG 3.1's `RandomTrailers`/`DisableCookies`)
  is fixed by the AmneziaWG version that authored the conf and discovered there by the
  daemon. The contract carries obfuscation as a generic `{name: value}` map, not a fixed list;
  the manager learns the non-secret set from `state.obfuscation` and may retune **values** but
  never the set. `HeaderProtectionKey` is node-local: it is omitted from manager state and
  preserved by every `server.apply`; only an explicit node-local edit or full randomization can
  change it. **Interface render = merge, not rebuild (decided):** a `server.apply` overrides the
  network directives (`Address`, `ListenPort`, `MTU`, `DNS`) and retunes the **value** of any
  manager-editable obfuscation param already present, while **preserving every other
  `[Interface]` directive verbatim** — the `PrivateKey` and any param the push didn't touch. It
  never adds a param the conf lacks or drops one a newer AmneziaWG / provisioning put there
  (`render_interface(..., existing=conf)`).
  **Actual interface config is reported & mirrored (decided):** the daemon reads the live
  `[Interface]` config from `<iface>.conf` — `ListenPort`, `Address`, the derived client
  pool, `DNS`, `MTU`, the non-secret obfuscation map, and the server **public** key — and returns
  it in the `state` snapshot (CONTRACTS §`state`, `server` block). The manager mirrors that the
  same way it mirrors peers and shows the node's **actual** config in the UI; `desired` stays
  the push/edit vehicle and drift baseline only (§4). The private key and header-protection key
  are never read out; only the public key is derived on demand. Protocol detection still uses the
  complete local conf before manager-bound redaction.
- **Client address pool** — a CIDR (manager-set, per node) the daemon allocates client
  `/32`s from. Pools are per-node and may overlap across nodes (no cross-node coordination).
- **Peers** — a managed list per node, **authored on the node**. Each peer record:
  - `peer_id` (stable handle), `public_key`, optional `preshared_key`
  - `allowed_ips` — **always a single `/32`**: exactly the client's tunnel IP
  - `enabled`/disabled, account, created-at
  - The peer's **private key never enters a live `[Peer]` directive** and **never travels to
    the manager** (a `PeerRecord` has no private key). It rides the peer's **commented
    start-fence marker** (`privkey=…`, an awg-ignored comment) so the conf stays the **single
    source of truth** able to re-render this peer's client conf at any time (decided — enables
    `credential`, below). Same secrecy class as the `[Interface] PrivateKey` and PSKs already
    in the 0600 conf.
  - Operations:
    - **create** — daemon generates a keypair **and a PSK** (the PSK from `awg genpsk` — never
      synthesized in the daemon), allocates a free `/32` from the pool, adds the `[Peer]`
      (`AllowedIPs = <that /32>`, `PresharedKey`, `PersistentKeepalive = 5`), applies (§4), and
      **emits the client `.conf`**, returning it + the peer record upward. A PSK and a 5-second
      keepalive are **node policy on every peer** — node-enforced invariants, not operator options
      (the `use_psk`/`keepalive` request fields are deprecated and ignored).
    - **remove** — daemon drops the `[Peer]`, frees the `/32`, applies.
    - **recreate** — remove + create with fresh keys (rotation); yields a new client conf, and
      re-applies the same policy (fresh PSK + 5-second keepalive), hardening a legacy peer too.
    - **credential** — re-render the peer's **CURRENT** client conf from the stored marker key
      (no rotation, no device write); the manager's "effective credential", recomputed in place
      from the conf so it can publish/refresh a peer's credential (§8). A peer authored before
      key persistence has no marker key and can't be re-rendered (recreate it to populate one).
    - **mass (batch) ops** — create / recreate / remove / enable-disable / credential can each be
      applied to a **set** of peers in one command: the daemon mutates the conf for every listed
      peer and applies **once** (a single `awg syncconf`, or none for a credential batch), not per
      peer (§4). Per-peer failures are reported individually without failing the batch — except
      **create**, which allocates a `/32` per peer and is all-or-nothing (a pool exhaustion fails
      the whole batch). Wire: CONTRACTS `peer.*_batch` → `peer.batch_result`.

**Peer tracking in the conf (decided).** The awg conf is the **single source of truth** for
peers on the node — no sidecar. Each managed `[Peer]` is wrapped in fenced comment markers
carrying only what the wg format can't hold (`peer_id`, `account`, created-at), so the daemon
parses the file back into the peer set and rewrites it deterministically both ways:

```ini
# vpsfleet:peer peer_id=<uuid> account="laptop" created=<iso8601> privkey="<client privkey>"
[Peer]
PublicKey = <client pubkey>
PresharedKey = <psk>          # always on new peers (node policy); absent only on legacy peers
AllowedIPs = 10.8.0.2/32      # the peer's single /32
PersistentKeepalive = 5       # node policy: 5-second keepalive on every peer
# vpsfleet:end peer_id=<uuid>
```

Rules:

- **Ownership** — only the span between a `vpsfleet:peer` / `vpsfleet:end` pair is daemon-owned;
  the `[Interface]` block and any hand-added lines **outside** the fences are preserved untouched
  on rewrite.
- **Enable/disable = comment toggle** — disabling a peer **comments out its body lines** (each
  `[Peer]` directive prefixed with `#`); enabling **uncomments** them. The fence stays either way, so
  the keypair and `/32` are **never regenerated** by a toggle. `enabled` is read back from whether
  the body is commented, not from a marker field.
- **`has_psk` is derived** — a peer has a PSK iff a `PresharedKey` directive is present in its
  body (commented or not); there is no separate marker flag.
- **Client key in the marker** — the client **private** key rides the start-fence marker
  (`privkey="…"`); awg ignores the comment, so it never affects the live device, and it never
  leaves the node in a `PeerRecord`. It exists so the daemon can re-render the exact client
  conf on demand (`credential`) without rotating keys — the conf, not a one-shot at create,
  is the source of truth for a peer's credential.
- **IPAM from the conf** — the `/32` lives in `AllowedIPs` (kept in the commented body while
  disabled), so allocations are derivable from the conf — no separate ledger.
- **No drift impact** — the markers are comments: awg-quick ignores them, and they are **not**
  part of the server `content_hash` (taken over normalized server fields only,
  CONTRACTS §`server.apply`), so they never perturb drift detection.
- **Stable mapping** — the manager's `peer_id` ↔ the on-node block keys off the rotation-stable
  `/32`, not the public key (which `recreate` changes).

**Source of truth**: because keys/IP/conf are generated node-side, the daemon authors peer
contents and the manager **mirrors** them; the heartbeat's applied `hash` plus an explicit
state report let the manager detect drift. Cross-node coordination: none — peers belong to
exactly one node (§0).

**Accounts & peer membership (decided).** Every peer belongs to **exactly one account**,
identified by the `account` **identity** string in its conf marker (`account="…"`); one
account groups zero, one, or many peers. The identity is the **definitive link** and is
**immutable** — it is chosen when the peer is **created** and baked into the conf (the source
of truth), and **carried verbatim** through `recreate` (key rotation keeps a peer's account)
and enable/disable. The manager keeps an account **catalog** keyed by that identity (unique)
and **mirrors** the identities it sees in node confs; it never authors the link independently.

**Peers are never reassigned between accounts (decided).** There is **no relabel operation** —
the only peer mutations are create / remove / recreate / enable-disable, and none of them moves
a peer to a different account. Reassigning would mean rewriting the conf marker across the
fleet, which the protocol deliberately does not offer. To move a client to another account,
**remove the peer and create a new one** under that account (a new keypair / client conf). The
manager mirrors this: it refuses to delete an account while any peer still references its
identity (the deletion wouldn't stick — the next mirror sync re-creates it).

**Migrating an account to another node (decided).** The Accounts view can move a selected
account's peers onto a chosen **target node**. Because a peer belongs to exactly one node and
its `/32`, keypair, endpoint and therefore its `vpn://` credential are node-authored (§0/§5),
a node move is the node-scoped analog of *remove + create*: for each account the manager
**creates** the same number of fresh peers on the target (same account identity), reproduces
their enabled/disabled state, **verifies** them, and only then **removes** the originals on the
source node(s). The source peers are never deleted until the replacements verify, so a failure
never loses peers; the new credentials necessarily differ from the old (new keys / IP /
endpoint), so users **re-import** them. Peers already on the target are left untouched
(consolidate). It reuses the existing peer batch commands — no new wire type. **Uniform-state
rule:** an account's peers must be uniformly **all-enabled or all-disabled**; migration
**refuses** an account that has *both* (it will not guess which state to reproduce) and asks
the operator to normalize it first (enable all or disable all).

**Emitted client conf** contains: client private key, server public key, the server endpoint
(the node's **detected public IP** + the conf's `ListenPort` — the node knows its own public
address, so nothing about it is configured), the node's obfuscation params, `Address = <the
/32>`, and a client-side `AllowedIPs`.
**[OPEN]** default client `AllowedIPs` — full-tunnel (`0.0.0.0/0, ::/0`) vs split. The conf
carries a private key and travels broker → manager → operator, so it relies on AMQP TLS +
operator auth. It is **the same text** whether emitted at create/recreate or re-rendered later
by `credential` — deterministic from the conf — which is what lets the manager detect a stale
**published** credential by a plain text compare (§8). The manager does **not** persist the
*effective* conf (recomputed on demand); it persists only the operator-curated **published**
snapshot (§8), which carries client secrets and is held at the same secrecy class as the node
conf.

### 5.1 Second per-peer service: the MTProto proxy

A node may **also** serve every one of its peers an MTProto proxy link, opt-in per node via
`[mtproto] enabled`. It is a second service alongside AmneziaWG, not a replacement: a peer
gets both, and losing one never affects the other.

- **Source of truth** is a daemon-owned **ledger**, `/etc/mtprotoproxy/users.json`: the
  node-wide `port` + FakeTLS `domain`, plus one entry per peer holding a 16-byte secret and
  an `enabled` flag. It is the mtproto analog of the awg conf — the daemon caches nothing and
  re-reads it for every op. Written atomically at **0640**, in a `root:mtproxy` setgid dir, so
  the non-root proxy reads it by group.
- **Why it is top-level and not under `/etc/vpsfleet`.** This is the only place in the fleet
  where a *non-root* identity reads a file the root daemon writes, and group-read is not
  sufficient on its own: every ancestor directory must also be **searchable** by `mtproxy`.
  The daemon's own config dir is `0750 root:root` and `installer_lib.ensure_config()`
  re-asserts that on every install/update, so a ledger beneath it is permanently unreachable —
  the proxy restart-loops on `PermissionError` while the dir's own mode looks correct, and any
  manual `chmod` is reverted by the next `update.py`. `/etc` is `0755`, so `/etc/mtprotoproxy`
  is reachable by construction. `instantiate-mtproto.py` simulates the kernel's permission
  check across the whole path chain and refuses to finish if the proxy could not read the
  files, rather than reporting success and leaving the operator to discover it from
  `journalctl`.
- **The proxy consumes it** through a generated shim `config.py` that sources `PORT`,
  `TLS_DOMAIN` and the ENABLED peers' secrets from the ledger. A **disabled** peer keeps its
  entry (so re-enabling restores the same link) but is withheld from the live set — the
  mtproto analog of awg's `[Peer]` comment-toggle.
- **Apply is a hot reload, not a restart**: the daemon rewrites the ledger and sends
  `SIGUSR2` to the unit, which mtprotoproxy handles by re-reading its config in place — no
  dropped connections. One reload per batch, exactly as awg does one `syncconf` per batch.
  Only a `port`/`domain` change needs a real restart (`modify-mtproto.py`).
- **Deliverable**: `https://t.me/proxy?server=<public IP>&port=<port>&secret=ee<key><domain
  hex>`. It embeds the peer's secret, so it is a **credential** in the §7 sense.
- **Lifecycle coupling is best-effort.** Peer create/remove/enable mint/drop/toggle the secret
  alongside the awg op, but a proxy failure must never fail the awg peer, so it is logged and
  swallowed. Two rules keep that from meaning "silently divergent":
  1. **Failure direction is per op.** An op that GRANTS access (create, rotate) rolls the
     ledger back if the reload fails — otherwise a secret nobody was told about goes live at
     the next unrelated reload. An op that REVOKES (remove, disable) keeps its write, because
     the file is then already correct and the next reload applies it.
  2. **Reconciliation.** At daemon startup and on every `node.resync`, the ledger is
     re-derived from the awg conf: entries with no matching peer are dropped and each
     survivor's `enabled` is mirrored. Without it an orphaned secret would keep working
     forever — a deleted customer retaining service, with the manager's row already gone.
     A conf that cannot be READ is never treated as "no peers"; the pass skips instead.
- **Rotate / refresh** are mtproto-only ops (`peer.mtproto_rotate_batch`,
  `peer.mtproto_refresh_batch`), independent of awg key rotation. Rotate is create-or-replace
  (also the backfill path for peers that predate mtproto) plus one reload; refresh re-renders
  the CURRENT link from the stored secret with no write and no reload.
- **`mtproto_enabled` in `state`** reports whether the node is ACTUALLY serving — opted in,
  unit active, ledger readable — the same "is it really up?" contract as `portal_enabled`,
  and the tri-state `None` still means "never reported".

---

## 5.2 AWG 3.1 host and conf migration

Production nodes run AmneziaWG 3.1+ tools and userspace. The daemon verifies both at
startup; `update.py` verifies them again before touching the conf. Existing legacy confs are
migrated by `update.py` (or explicitly by `modify-awg-conf.py --migrate-awg31 --restart`),
never by an unsupervised daemon-start write.

The migration preserves all valid existing values, peers, comments, and applied
`generation`/`content_hash`; it raises existing S values below 12 to 12 and supplies missing S
values as 12 when header protection requires them. It adds missing `HeaderProtectionKey` (one
`awg genkey` result, stable thereafter), `ContentPaddingAddition = 10-100`, `RekeyAfterTime =
100-120`, `RekeyTimeout = 3-7`, `RejectAfterTime = 150-180`, `KeepaliveTimeout = 5-15`,
`MaxHandshakeAttempts = 15-20`, `RandomTrailers = on`, and `DisableCookies = on`. Existing valid
explicit `off` values are retained. Directive names are handled case-insensitively, while the
shared validator applies the actual AWG 3.1 grammar and rejects a malformed merged conf before
any write.

The updater stops only the node daemon, writes a unique 0600 `*.pre-awg31-*.bak` and a transient
0600 `<iface>.conf.awg31-recovery.json`, atomically writes the merged conf, restarts `awg-quick`
at most once, and verifies ListenPort plus semantic values from the actual `awg showconf` (so
numeric booleans and canonical ranges compare correctly). The recovery record contains the
pre/post migration confs with the same secrecy requirements and is removed only after verified
apply or restoration; the timestamped backup remains. Failures restore exact original bytes and
verify the original live state before the daemon is restarted; restore failure leaves the daemon
stopped and the backup path in the error. Recovery metadata makes interruptions before/after the
conf write or live apply resumable without key regeneration or an unnecessary second flap. AWG
subprocesses are bounded, and a no-op update checks the live port as well as obfuscation state.
`update.py --skip-awg-migration` bypasses this step; `--dry-run` performs local/offline inspection
without host probes or service/key/file side effects. `install.py` performs only host preflight
and never migrates or starts services.

This is deliberately a maintenance-window protocol change: the AWG restart flaps the tunnel,
and all AWG credentials issued before migration must be refreshed and redistributed.
`DisableCookies = on` follows the upstream 3.1 profile and disables cookie-based under-load
protection. See `ROLLBACK.md` for exact recovery.

## 6. Node daemon (`fl-node-daemon`)

Its entire job: **(1)** apply awg-go config on command, **(2)** emit 1-Hz heartbeats.

### 6.1 Apply path

- Maintain the outbound AMQP connection (auto-reconnect w/ backoff); consume `cmd.<node_id>`.
- On a server-config push: write the awg-go config file (atomically; `0600`, root-owned),
  then restart `awg-quick@<iface>` (a server-config push is an `[Interface]` change) and verify it’s up. Emit a `result` event with the applied hash.
- On a peer **create/recreate**: generate the keypair **and a PSK** (`awg genpsk`), allocate a
  `/32` from the node's pool, add the `[Peer]` (with `PersistentKeepalive = 5` — PSK + 5-second
  keepalive are node policy on every peer), apply via `awg syncconf` (no tunnel flap), then **emit
  and return the client `.conf`** plus the peer record. On **remove**: drop the `[Peer]`, free the
  `/32`, syncconf.
- On a **mass (batch) peer op** (`peer.*_batch`): apply the same mutation to every listed peer in
  one read→modify→write cycle and `syncconf` **once** (§4/§5), replying with a single
  `peer.batch_result` of per-peer outcomes. A credential batch is pure read+render (no syncconf).
  A **create** batch allocates a `/32` per peer incrementally from the same conf and is
  all-or-nothing (a pool exhaustion fails the whole batch before any write).
- Touches only the awg-go config file(s), the awg-go service, and its own peer/IP-allocation
  state. No routes or other system state.

### 6.2 Heartbeat (1 Hz)

Every second, publish a small heartbeat to `fleet.heartbeat`. Condensed condition info,
e.g.:

- `node_id`, `seq`/`ts`
- **awg-go service**: running / stopped / failed; active `ListenPort`; interface up/down
- **applied config**: `generation` + `hash` (so the manager sees drift without a separate call)
- **system**: load avg, cpu %, mem used/total, disk %, uptime

Keep the payload tiny (it's 1/sec/node). Manager marks a node **down** after N missed
heartbeats (e.g. 3–5 s). **[OPEN]** exact field set and size budget.

The heartbeat deliberately carries **only** the applied `generation`/`hash`, not the full
`[Interface]` config — the actual server config is fetched out-of-band via the `state`
snapshot (`node.resync`), which the manager mirrors and the UI shows (§4, §5).

**Network-usage telemetry (`net.usage`, ~5 s).** Realtime throughput is a *separate*
message published on the **same `fleet.heartbeat` exchange** (transient, TTL'd — so it
needs no new broker topology; the manager dispatches `hb.in` by envelope `type`). It
carries the node's **overall** uplink rx/tx and **per-peer** rx/tx, all in **Mbit/s**
(from `/proc/net/dev` for the default-route NIC and `awg show <iface> transfer` for peers,
each differenced over a measured interval), **plus each peer's seconds-since-last-handshake**
(`awg show <iface> latest-handshakes`) — the per-peer connection-liveness signal. It is kept
off the 1-Hz beat on purpose: the beat stays tiny and fork-free, while the potentially large
per-peer array streams at its own slower cadence and is sampled off the event loop (like the
awg-status snapshot). It is **not** a liveness signal for the node — the heartbeat remains the
sole up/down source. The manager re-broadcasts each frame to the browser as a `net_usage` WS
delta (and folds the latest into the node summary, so a just-connected client is primed without
waiting a cycle). The UI shows it live: the **node card**'s *Inbound/Outbound* (the node's
overall rx/tx, `x.xxx Mbit/s`), the **Peers** table's per-peer *Upload/Download* columns (peer
rx/tx), and a per-peer *Connection* badge derived from the handshake age (**connected** within
~3 min — matching the heartbeat's `handshakes_active` window — else **offline**). All go dashed
/ unknown when the node isn't live — throughput is a "now" quantity, so a frozen non-zero rate
would misread as traffic on a dead node, and a stale handshake age can't confirm a live tunnel.

### 6.3 Privileges

Runs **as root** in a hardened systemd unit (§8): it writes `/etc/amnezia/amneziawg/<iface>.conf`,
applies peer-set changes with `awg syncconf` and `[Interface]` changes with
`systemctl restart awg-quick@<iface>` (§4). `amneziawg-go` is userspace, so `syncconf` talks to its
UAPI socket under `/var/run` (root-owned, reachable through the hardened unit) — no network
capability is required, so the unit **drops both `CAP_NET_ADMIN` and `CAP_NET_RAW`** as before.

With the second service enabled it also writes `/etc/mtprotoproxy` (the ledger, §5.1) and
signals the proxy unit. That path is listed in `ReadWritePaths=` **with a `-` prefix**: it only
exists after `instantiate-mtproto.py` runs, and systemd fails mount-namespace setup — the unit
would not start at all — for a listed path that is missing and unprefixed.

The **proxy** runs under its own much tighter unit: a dedicated non-root `mtproxy` user, no
capabilities beyond `CAP_NET_BIND_SERVICE` (to bind :443), `ProtectSystem=strict` and no
writable paths at all — it only ever reads the ledger. That split is deliberate: the daemon is
root but speaks only to the broker, while the proxy terminates arbitrary inbound TCP from the
internet and therefore holds no privilege worth stealing.

---

## 7. Security model

- **Broker transport**: AMQP over **TLS (5671)**. **Auth: per-node username/password
  (decided)** — server-side TLS only. The broker presents a **public-CA cert
  (Let's Encrypt)**, so nodes verify it against the system trust store (hostname must
  match; no `ca_cert` needed). No client certificates: a node authenticates with its
  per-node broker credential. The `broker.url` host must equal the cert's FQDN.
- **Per-node least privilege**: each node's broker credential may publish only
  `hb.<node_id>` / `event.<node_id>.*` / `reply.<node_id>.*` and consume only `cmd.<node_id>`.
  RPC replies ride the dedicated `fleet.replies` topic exchange rather than the default
  exchange precisely so this scoping holds: default-exchange write can't be pinned to a
  routing key, and would let a node publish straight to any queue — including another node's
  `cmd.<id>`. A compromised node can't command or impersonate others.
- **Server keys**: the server private key never leaves the node — it is **provisioned at
  awg install time (out of daemon scope)** and the daemon only reads it statelessly from
  `<iface>.conf`, **never generating** it; a missing key is a hard error (§5). The manager
  sees only the public key.
- **Client keys & published credentials**: a client private key is generated on the node and
  now persisted in the peer's awg-conf marker (§5) — same secrecy class as the server key and
  PSKs already in that 0600 conf — so the node can re-render a peer's conf on demand. The
  manager never mirrors client keys, but it **does** persist the operator-curated **published**
  credential snapshot (`published_credentials`, §8), whose text contains the client private
  key. That store therefore holds client secrets and must be protected like the node conf; the
  *effective* credential is never persisted (recomputed in place). **[OPEN]** encrypt the
  published snapshot at rest.
- **AWG 3.1 header protection**: `HeaderProtectionKey` is a shared per-node credential,
  generated by `awg genkey` and stored only in the node's 0600 conf and emitted client
  credentials. It is excluded from `state`, desired configs, manager storage, REST/WS payloads,
  and the admin UI; manager startup scrubs copies persisted by older versions without changing
  generations or hashes. Peer operations, manager applies, and repeated updates preserve it;
  only explicit node-local edits/full randomization rotate it. Operator diffs redact its value
  (and private/PSK values). Host tools/userspace versions and the actual config protocol ride
  `state` as `awg_tools_version`, `awg_go_version`, and `awg_protocol_version`, never the heartbeat.
- **MTProto secrets** (§5.1): each peer's 16-byte proxy secret lives in the node's ledger
  (0640, `root:mtproxy`) — it is symmetric and must be live for the peer to connect, so unlike
  the awg client key it cannot be hidden from the process that uses it. The published
  `t.me/proxy` link **embeds** that secret, so `published_mtproto` on the manager is the same
  secrecy class as `published_credentials` and the same **[OPEN]** encrypt-at-rest applies to
  both. The link is a bearer credential with no second factor: anyone holding it has the
  peer's proxy access until an operator rotates it.
- **Operator auth** (frontend ↔ backend): **single admin, opaque session cookie — decided**.
  `POST /api/login` checks the password (kept in a 0600 file, never in the INI), mints an
  in-memory token, and sets it as an HttpOnly `SameSite=Strict` cookie the browser replays on
  `/api` and the `/ws` upgrade. No RBAC, no token signing/persistence — tokens die on logout,
  expiry, or restart. See `manage_back/auth.py`.
- **Node enrollment**: how a fresh node gets `node_id` + broker credential + CA trust —
  **[OPEN]** (one-time token? manual?).

---

## 8. Manager backend (`fl-manage-back`) & deployment

- **HTTP/WS API** for the frontend. **`aiohttp` — decided** (loopback-bound; nginx terminates TLS).
- **AMQP client** (aio-pika): pushes config to `cmd.<node_id>`; consumes `hb.in` + `events.in`.
- **Persistence**: per-node config store (version history) + accounts + billing ledger, in
  **PostgreSQL** (decision #9). `manage_back/store.py` is an async `psycopg` (v3) store over an
  `AsyncConnectionPool`; the service connects locally as role `vpsfleet` over `127.0.0.1` (scram,
  password in a 0600 file — `[store] password_file`). The schema is created on first connect
  (`_ensure_schema`, `CREATE TABLE IF NOT EXISTS`; money is `BIGINT` kopecks, `transactions.seq`
  is an identity tiebreaker). **Migrations = idempotent DDL replayed on every start, no
  framework.** `_SCHEMA_STATEMENTS` runs inside one transaction each time the service opens the
  pool; a new column ships as an `ALTER TABLE … ADD COLUMN IF NOT EXISTS` appended beside its
  `CREATE` (see the billing columns, and `nodes.portal_enabled`), so a `git pull` + `systemctl
  restart` *is* the whole migration — deliberately no version table or migration tool at this
  fleet size, and no hand-applied DDL (which would drift from `_SCHEMA_STATEMENTS`). Because the
  statements share one transaction, a failed `ALTER` aborts startup rather than leaving a
  half-migrated schema. One-time DB setup was an operator/**superuser** step: give role
  `vpsfleet` ownership of the `vpsfleet` database's `public` schema, set its password, and add the
  `pg_hba.conf` rule (`host vpsfleet vpsfleet 127.0.0.1/32 scram-sha-256`). That provisioning has
  since been done on prod (the MCP role `mcp` is now a member of `vpsfleet` and can `SET ROLE
  vpsfleet`), but it remains a superuser-only bootstrap that the service itself never performs.
- **Accounts**: a manager-side catalog of user accounts keyed by an **immutable, unique
  `identity`** (plus a free-text `comment`). The peer↔account link is that identity in each
  peer's conf marker (§5) — the DB **mirrors** it (auto-created from reported peers), never
  authoring it. The API creates/lists/deletes accounts and lists an account's peers across
  nodes. **Peers are never reassigned between accounts** (§5, no relabel op); an account
  delete is refused while any peer still references its identity.
- **Peers & published credentials**: a fleet-wide peer view (`GET /api/peers`) lists every
  mirrored peer with its node, status, account, and a **published-credential status**. Model:
  the **effective** credential is the client conf recomputed in place from the node conf
  (`peer.credential`, never persisted — node = source of truth, §5); the **published**
  credential is the snapshot last handed to the user, which the manager **does** persist
  (`published_credentials`). Status is a plain text compare of the two — `valid` (equal),
  `outdated` (the peer's conf or the node's endpoint changed since publishing), `none` (never
  published), or `unknown` (node offline / can't render). Create and recreate auto-publish the
  conf they issue; `POST …/peers/{pid}/credential` re-publishes from the current effective conf
  (the operator's "update credential", offered only when `outdated`/`none`); `GET …/credential`
  returns the published text to copy; deleting a peer discards its snapshot. The list also
  surfaces `credential.description` — the AmneziaVPN connection name (`stsh-awg-<hash>`)
  embedded in the published `vpn://` link, **decoded on read** from the stored snapshot and
  never itself persisted (a small manager-side decoder, `manage_back/clientcred.py`; `null`
  when nothing's published or the snapshot can't be decoded). The **second service** (§5.1)
  carries its own independent copy of exactly this model in `published_mtproto`, with the same
  four statuses against the peer's `t.me/proxy` link: the effective link comes from
  `peer.mtproto_refresh_batch` (one chunked RPC per node, since the node rejects an over-size
  batch wholesale), `POST …/peers/batch/mtproto/rotate` mints and publishes new secrets — also
  the backfill path for peers that predate mtproto — and `…/mtproto/refresh` re-publishes the
  current link after a node's public IP, port or domain changed. Re-generate
  (`recreate`, key rotation) and delete are confirm-gated in the UI.
- **Mass (batch) peer ops**: fleet-wide endpoints `POST /api/peers/batch/{recreate|remove|
  enabled|credential}` take a flat selection `{peers:[{node_id, peer_id}, …]}`, **group it by
  node**, and issue **one batch RPC per node concurrently** (`peer.*_batch`, §4/CONTRACTS) — so
  each node applies its config **once** (peers on different nodes are different confs, so N nodes
  = N single applies). The node conf is the source of truth, so the manager does **not**
  pre-validate the selection against the (possibly stale) mirror: it mirrors only the successful
  per-peer outcomes (recreate → upsert record + publish new credential; remove → drop record +
  snapshot; enable/disable → upsert; credential → publish), exactly as the single-peer ops do. A
  per-peer failure is reported in-line; a node-level failure (RPC timeout, broker down, or a
  whole-batch `result{ok:false}`) fails every peer requested on that node. The response is a flat
  per-peer result list plus a per-node `applied` map and an ok/failed summary.
- **Mass create**: `POST /api/nodes/{id}/peers/batch` bulk-provisions peers on **one** node in a
  **single apply**. The body is per-account counts `{items:[{account_id, count}, …]}` (many
  accounts on the same node); the manager resolves/validates each account, mints a UUID `peer_id`
  per peer, and issues **one** `peer.create_batch` RPC → one `awg syncconf` on the node. It reuses
  the same batch plumbing (mirror successes = upsert record + publish credential; node-level
  failure fails every peer) and returns the same `{results, applied, summary}` shape. Because
  create allocates a `/32` per peer, the node makes it all-or-nothing: a pool exhaustion comes
  back as a whole-batch failure and nothing is created or mirrored.
- **Billing / transactions (manager-local, decided).** A per-account money **ledger**, entirely
  manager-side — it **never touches a node or the broker**, and adds no contract types. Endpoints:
  `GET /api/transactions` (whole ledger, newest first; the UI filters client-side),
  `POST /api/transactions` `{account_id, type, amount, comment?}`, and
  `POST /api/transactions/{tid}/revert`. Each entry is **immutable** except a one-way `status`
  flip to `reverted`; there is **no delete**. Money is stored as **signed integer kopecks** (>0
  deposit, <0 debit; never 0) so sums are exact. The three **types** —
  `manual_deposit` (+), `manual_debit` (−), `billing_auto_debit` (−) — fix both the **sign** and
  the **author** (`admin` for the manual pair, `auto_billing` for the auto-debit), both **derived
  server-side** from the type (a client-supplied author is ignored). The account **balance is
  never stored**: it is summed live from **active** rows (`SUM(amount_kopecks) WHERE
  status='active'`), exposed as `balance_kopecks` on the accounts list and as the Transactions
  view's totals. Reverting drops an entry from the balance (fix a mistake with a compensating
  entry). An account **can't be deleted while it has transactions** (financial history persists —
  the same guard shape as "refuse while peers linked"), which also keeps its `account_id` link
  stable.
- **Automatic daily billing (manager-local, shipped).** The scheduler that writes the
  `billing_auto_debit` rows above. Each account carries a **per-peer DAILY price**
  (`daily_price_kopecks`; 0 = billing off) set via the UI. A nightly engine
  (`manage_back/billing.py`, a background task beside the liveness sweeper) debits
  `daily_price × peer_count` **once per calendar day** as a `billing_auto_debit` — **daily**, not
  monthly, so mid-cycle peer add/remove is billed for exactly the peer-days that existed and can't
  be gamed by deleting peers before a monthly charge date. It runs "in the night" (after a
  configurable hour in `Europe/Moscow`), gated per account by a `last_charged_date` guard so it is
  idempotent and downtime-safe (a missed night charges the next; days are never back-filled). **All
  linked peers** count (enabled or disabled), keeping the suspend/resume math coherent.
  **Enforcement:** if an account can't afford **one day** (`balance < price × peers`), the biller
  **disables all its peers** on their nodes and latches `billing_suspended` (the unaffordable day is
  forgiven — no debit); it reuses the existing `peer.set_enabled` batch, so it adds **no new wire
  types** and stays manager-local except for that (dis)enable. **Resume** is immediate on a
  qualifying top-up: `POST /api/transactions` re-enables the peers the moment a `manual_deposit`
  funds a suspended account back to ≥ one day's charge; the nightly pass is the backstop for any
  other refund. The peer batch-op engine both paths share lives in `manage_back/peerops.py`
  (depends only on the store + broker, so the biller reuses it without the HTTP layer).
- **Live UI**: WebSocket pushing node liveness/drift derived from the 1-Hz heartbeats. The
  node card's **server config is the node's actual `[Interface]`, mirrored from its conf** (§4):
  the frontend re-syncs each online node (`node.resync`) on start and on every refresh, the
  manager stores the returned `state.server`, and the card renders it. Heartbeats keep the
  card live between syncs; they never carry the full config.
- **Deployment**: both Python services as **RHEL systemd units**; harden
  (`NoNewPrivileges`, `ProtectSystem=strict`, `CAP_NET_ADMIN` only on the daemon). RabbitMQ
  on the managing server. **Frontend served by nginx in production** (it terminates TLS,
  serves `fl-manage-front/`, and reverse-proxies `/api` + `/ws`); the backend can also serve
  it via the optional `static_dir` for local dev — **decided**. Target RHEL
  system Python 3 (**[OPEN]** min version; assume 3.9+), venv per service. Backing a shipped
  change out again — per feature, in the order that keeps the half-rolled-back fleet sane — is
  `ROLLBACK.md`.

---

## 9. Repository layout (target)

```
vpsfleet/
├── ARCHITECTURE.md          # this file
├── fl-manage-front/         # static UI (vanilla HTML/CSS/ES modules, no build step)
├── fl-manage-back/          # asyncio backend + systemd unit
├── fl-node-daemon/          # asyncio daemon + systemd unit
└── shared/
    ├── CONTRACTS.md        # control-plane protocol spec (v1)  -- built
    ├── contracts/          # stdlib-only package, vendored by both services
    └── tests/
```

Both Python services **vendor** `shared/contracts` (zero third-party deps) so the wire
protocol has one source of truth. Spec: [shared/CONTRACTS.md](shared/CONTRACTS.md).

---

## 10. Open decisions

| # | Topic | Question | Leaning |
|---|---|---|---|
| ~~1~~ | Apply mechanism | restart vs live `syncconf` | **`awg syncconf` for peer-set changes (no flap); `systemctl restart awg-quick@<iface>` only for `[Interface]`/obfuscation changes + bring-up. Userspace `amneziawg-go` → `syncconf` via root-owned UAPI socket, daemon keeps dropping `CAP_NET_ADMIN`/`CAP_NET_RAW` — decided** |
| ~~2~~ | Server key custody | Manager stores vs daemon keeps, manager sees pubkey only | **Provisioned once at awg install (out of daemon scope); daemon reads `[Interface] PrivateKey` statelessly and never generates it (missing key = hard error); manager sees pubkey only — decided** |
| ~~3a~~ | Peer key generation | Node daemon vs manager/browser | **Node daemon — decided** |
| ~~3b~~ | Peer AllowedIPs | Manual vs IPAM | **Always /32 client IP — decided** |
| ~~3c~~ | End-user artifact | conf/QR vs config-only | **Daemon emits client .conf — decided** |
| 3d | Client default AllowedIPs | Full-tunnel `0.0.0.0/0` vs split | TBD |
| ~~3e~~ | Peer tracking on node | Sidecar state file vs in-conf comment markers | **In-conf fenced comment markers (`# vpsfleet:peer … / vpsfleet:end`); conf is the single source of truth. Fence carries `peer_id`, `account`, created-at; enable/disable = commenting/uncommenting the `[Peer]` body (no cred regen); `has_psk` derived from a `PresharedKey` directive; IPAM derived from `AllowedIPs`; map keyed on the rotation-stable `/32` — decided** |
| 4 | Heartbeat fields | Exact condensed field set | **Defined in contracts v1** (size budget TBD) |
| 5 | Heartbeat queueing | Shared TTL queue vs last-value-per-node | TBD |
| ~~6~~ | Broker auth | TLS client certs vs per-node user/pass | **Per-node user/pass; server-side TLS via public CA (Let's Encrypt), no client certs — decided** |
| 7 | Node enrollment | How a new node bootstraps creds/trust | TBD |
| ~~8~~ | Backend framework | aiohttp vs FastAPI | **aiohttp — decided** |
| ~~9~~ | Persistence | SQLite vs PostgreSQL | **PostgreSQL — decided.** Async `psycopg` (v3) `AsyncConnectionPool` (`store.py`); service connects locally as role `vpsfleet` over loopback (scram); schema auto-created on first connect. Started fresh (no SQLite data carried over). One-time role ownership/password + `pg_hba` is an operator (superuser) step |
| ~~10~~ | Frontend serving | backend vs nginx | **nginx in prod; backend `static_dir` for dev — decided** |
| ~~11~~ | Shared contracts | `shared/` package vs duplication | **`shared/contracts` — decided** |
| ~~12~~ | Wire format | JSON vs msgpack | **JSON — decided** |
| ~~13~~ | Operator auth | single user vs RBAC | **Single admin, opaque session cookie — decided** |
| 14 | Min Python version | 3.9 (RHEL 9 default) vs newer | 3.9+ |
| ~~15~~ | Server config shown on the card | Manager's desired vs the node's actual conf | **Node's actual `[Interface]`, reported in `state` and mirrored like peers; `desired` kept only as the edit/push vehicle + drift baseline. Refreshed by an `node.resync` RPC per online node on start/refresh, and an operator config push (`PUT /config`) is an RPC whose success reply IS the post-apply re-read `state` — so the UI shows ground truth immediately after a push — decided** |

---

## 11. Suggested build order

1. **Contracts** ✅ — message envelope, config-push schema (interface + peer list), heartbeat
   schema. Built in [shared/contracts](shared/contracts) + [shared/CONTRACTS.md](shared/CONTRACTS.md); round-trip tested.
2. **Node daemon** — AMQP client, config apply (write + restart), 1-Hz heartbeat.
3. **Manager backend** — config store + versioning, peer CRUD, heartbeat sink/liveness, AMQP wiring, API.
4. **Frontend** — fleet status board ✅ (auth/login, live node grid over `/ws`, responsive
   layout, served by nginx with revalidate-on-load caching) and accounts CRUD ✅. The node
   card shows the node's **actual** server config, mirrored from its conf via a per-node
   `node.resync` on start/refresh (§4). **Pending:** server-config **editor** (the push side),
   peer manager, and per-node detail view (backend endpoints already exist).
5. **Packaging** — systemd units, RabbitMQ provisioning, node enrollment.
