"""Message envelope shared by every control-plane message.

Wire format is JSON. The envelope carries routing/identity fields; `payload`
holds the type-specific body (already JSON-able). Use `messages.decode_payload`
to turn `payload` back into its typed dataclass.
"""
import dataclasses
import json
import typing
import uuid
from datetime import datetime, timezone
from enum import Enum

from .serde import from_jsonable, to_jsonable

SCHEMA_VERSION = 1


class MessageType(str, Enum):
    # Manager -> daemon (exchange fleet.commands)
    SERVER_APPLY = "server.apply"      # push desired server/interface config
    PEER_CREATE = "peer.create"        # RPC: create a peer, returns client conf
    PEER_REMOVE = "peer.remove"        # remove a peer
    PEER_RECREATE = "peer.recreate"    # rotate a peer's keys, returns new conf
    PEER_SET_ENABLED = "peer.set_enabled"  # enable/disable a peer (comment toggle)
    PEER_CREDENTIAL = "peer.credential"  # RPC: re-render a peer's CURRENT client conf
                                         # from the node conf (no key rotation),
                                         # replies peer.created carrying the conf
    # Mass (batch) peer ops: mutate the conf for every listed peer, then apply ONCE
    # (a single `awg syncconf`, not one per peer). Each is an RPC replying with a
    # single peer.batch_result carrying per-peer outcomes (ARCHITECTURE §4).
    PEER_CREATE_BATCH = "peer.create_batch"          # RPC: create many peers (one apply)
    PEER_RECREATE_BATCH = "peer.recreate_batch"      # RPC: rotate keys for many peers
    PEER_REMOVE_BATCH = "peer.remove_batch"          # RPC: remove many peers
    PEER_SET_ENABLED_BATCH = "peer.set_enabled_batch"  # RPC: enable/disable many peers
    PEER_CREDENTIAL_BATCH = "peer.credential_batch"  # RPC: re-render many credentials
    # MTProto proxy — a SECOND per-peer service alongside AmneziaWG. Each peer on an
    # mtproto-enabled node also carries a unique per-peer secret in the node's proxy
    # config (the daemon-owned ledger, source of truth); the deliverable is a
    # ``https://t.me/proxy?...`` link. Creation/removal/enable ride the existing
    # peer.create*/remove*/set_enabled* ops (the daemon mints/removes/toggles the secret
    # alongside the awg peer). These two RPCs are the mtproto-only rotate/refresh; both
    # reuse ``PeerCredentialBatch`` (peer_ids) as their request and reply a single
    # ``peer.batch_result`` whose per-peer entries carry the link in ``mtproto``. Rotate
    # is create-or-replace (mints a fresh secret, also used to backfill peers that lack
    # one), then ONE reload (SIGUSR2, no dropped connections). Refresh re-renders the
    # CURRENT link from the stored secret (no new secret, no reload) — used to re-publish
    # after a public-IP change and to read the effective link for status.
    PEER_MTPROTO_ROTATE_BATCH = "peer.mtproto_rotate_batch"    # RPC: (re)mint secrets, one reload
    PEER_MTPROTO_REFRESH_BATCH = "peer.mtproto_refresh_batch"  # RPC: re-render current links (no reload)
    NODE_RESYNC = "node.resync"        # ask daemon to report full state
    PORTAL_SET_LINKS = "portal.set_links"  # push the customer-portal client-app download
                                           # links (fleet-wide; per-node on request or
                                           # broadcast on change). Node holds them in memory.
    PORTAL_SET_COMMENTS = "portal.set_comments"  # push a node's per-peer customer comments
                                                 # (peer_id -> text) in reply to a request or
                                                 # after a customer edit. Node holds them in memory.

    # Daemon -> manager (exchanges fleet.events / fleet.heartbeat)
    RESULT = "result"                  # generic command ack/result
    PEER_CREATED = "peer.created"      # reply to create/recreate (carries conf)
    PEER_REMOVED = "peer.removed"      # reply to remove
    PEER_UPDATED = "peer.updated"      # reply to set_enabled (carries the record)
    PEER_BATCH_RESULT = "peer.batch_result"  # reply to any peer.*_batch (per-peer outcomes)
    STATE = "state"                    # full state snapshot (resync reply)
    LOG = "log"                        # optional log line
    HEARTBEAT = "heartbeat"            # 1-Hz liveness + condensed health
    NET_USAGE = "net.usage"            # ~5-s realtime network throughput telemetry
                                       # (rides the heartbeat exchange, transient)
    PORTAL_LINKS_REQUEST = "portal.links_request"  # daemon asks the manager to push the
                                                   # current portal download links (on boot /
                                                   # reconnect); manager replies with
                                                   # portal.set_links to that node
    PORTAL_COMMENTS_REQUEST = "portal.comments_request"  # daemon asks the manager to push this
                                                         # node's per-peer customer comments (on
                                                         # boot / reconnect); manager replies with
                                                         # portal.set_comments to that node
    PORTAL_COMMENT_SET = "portal.comment_set"  # daemon relays a customer's per-peer comment edit
                                               # from the portal; manager validates + persists it
                                               # (JSON file) and replies portal.set_comments


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclasses.dataclass
class Envelope:
    v: int
    type: MessageType
    id: str
    node_id: str
    ts: str
    payload: dict
    corr_id: typing.Optional[str] = None   # links a reply to its command's `id`
    reply_to: typing.Optional[str] = None  # AMQP reply queue for RPC

    @classmethod
    def make(cls, msg_type: MessageType, node_id: str, payload,
             *, message_id: str = None, ts: str = None,
             corr_id: str = None, reply_to: str = None) -> "Envelope":
        return cls(
            v=SCHEMA_VERSION,
            type=msg_type,
            id=message_id or uuid.uuid4().hex,
            node_id=node_id,
            ts=ts or _now_iso(),
            payload=to_jsonable(payload),
            corr_id=corr_id,
            reply_to=reply_to,
        )

    def to_json(self) -> str:
        return json.dumps(to_jsonable(self), separators=(",", ":"))

    @classmethod
    def parse(cls, raw) -> "Envelope":
        if isinstance(raw, (bytes, bytearray)):
            raw = raw.decode("utf-8")
        return from_jsonable(cls, json.loads(raw))
