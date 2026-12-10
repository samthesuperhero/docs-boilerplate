"""Round-trip every message type through Envelope.to_json/parse + decode_payload.

Run: python -m pytest shared/tests/  (or: python shared/tests/test_roundtrip.py)
No third-party deps required for the __main__ path.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from shared.contracts import (  # noqa: E402
    AwgService, AwgStatus, ConfigStatus, Envelope, Heartbeat, MessageType,
    NodeResync, PeerBatchResult, PeerComment, PeerCreate, PeerCreateBatch, PeerCreateItem,
    PeerCreated, PeerCredential,
    PeerCredentialBatch, PeerOpResult, PeerRecord, PeerRecreate, PeerRecreateBatch,
    PeerRemove, PeerRemoveBatch, PeerRemoved, PeerSetEnabled, PeerSetEnabledBatch,
    PeerStats, PortalComments, PortalCommentSet, PortalCommentsRequest,
    Result, ServerApply, ServerInterface, StateSnapshot, SysStats,
    decode_payload, from_jsonable,
)

NODE = "node-abc"

# The manager-editable AWG 3.1 parameter family, including range/boolean values and
# all custom-signature slots. HeaderProtectionKey is node-local and excluded.
OBF = {
    "Jc": "4", "Jmin": "40", "Jmax": "70",
    "S1": "50", "S2": "100", "S3": "46", "S4": "12",
    "H1": "1696775470-1796857724", "H2": "2345678901", "H3": "245678901", "H4": "456789012",
    "I1": "<r 2><b 0x85800001000100000000>", "I2": "<rd 2>", "I3": "<rc 2>",
    "I4": "<r 4>", "I5": "<t>",
    "ContentPaddingAddition": "10-100", "RekeyAfterTime": "100-120",
    "RekeyTimeout": "3-7", "RejectAfterTime": "150-180", "KeepaliveTimeout": "5-15",
    "MaxHandshakeAttempts": "15-20", "RandomTrailers": "on", "DisableCookies": "on",
}

PEER = PeerRecord(peer_id="p1", public_key="PUBKEY=", allowed_ip="10.8.0.2/32",
                  account="laptop", enabled=True, has_psk=True, created_at="2026-06-14T00:00:00+00:00")

CASES = [
    (MessageType.SERVER_APPLY, ServerApply(generation=7, content_hash="abc123",
        listen_port=51820, address="10.8.0.1/24", obfuscation=OBF,
        client_pool="10.8.0.0/24", dns="1.1.1.1")),
    (MessageType.PEER_CREATE, PeerCreate(peer_id="p1", account="laptop", use_psk=True)),
    (MessageType.PEER_REMOVE, PeerRemove(peer_id="p1")),
    (MessageType.PEER_RECREATE, PeerRecreate(peer_id="p1", use_psk=False)),
    (MessageType.PEER_CREDENTIAL, PeerCredential(peer_id="p1")),
    (MessageType.PEER_CREATE_BATCH, PeerCreateBatch(peers=[
        PeerCreateItem(peer_id="p1", account="laptop"),
        PeerCreateItem(peer_id="p2", account="phone")])),
    (MessageType.PEER_RECREATE_BATCH, PeerRecreateBatch(peer_ids=["p1", "p2", "p3"])),
    (MessageType.PEER_REMOVE_BATCH, PeerRemoveBatch(peer_ids=["p1", "p2"])),
    (MessageType.PEER_SET_ENABLED_BATCH,
        PeerSetEnabledBatch(peer_ids=["p1", "p2"], enabled=False)),
    (MessageType.PEER_CREDENTIAL_BATCH, PeerCredentialBatch(peer_ids=["p1", "p2"])),
    # MTProto rotate/refresh batches reuse PeerCredentialBatch (a list of peer_ids).
    (MessageType.PEER_MTPROTO_ROTATE_BATCH, PeerCredentialBatch(peer_ids=["p1", "p2"])),
    (MessageType.PEER_MTPROTO_REFRESH_BATCH, PeerCredentialBatch(peer_ids=["p1"])),
    # Batch reply with a mixed set of outcomes: a full success (record + credential),
    # an mtproto-only success (carries ``mtproto``, no record/credential), and a failure
    # (error, no record) — locks in that Optional[PeerRecord]/credential/mtproto and the
    # ok=False (non-None) case round-trip.
    (MessageType.PEER_BATCH_RESULT, PeerBatchResult(ref="m1", generation=9, applied=True,
        results=[PeerOpResult(peer_id="p1", ok=True, peer=PEER, credential="vpn://AAAL..."),
                 PeerOpResult(peer_id="p2", ok=True,
                     mtproto="https://t.me/proxy?server=203.0.113.7&port=443&secret=ee00"),
                 PeerOpResult(peer_id="ghost", ok=False, error="unknown peer")])),
    (MessageType.NODE_RESYNC, NodeResync(reason="startup")),
    # Customer-portal per-peer comments. The comment_set case carries a payload full of
    # JSON metacharacters to prove the wire encoding contains them (no structural escape).
    (MessageType.PORTAL_COMMENT_SET, PortalCommentSet(
        peer_id="p1", account="laptop", comment='evil", "peers": {"x": 1}, "y": "')),
    (MessageType.PORTAL_COMMENTS_REQUEST, PortalCommentsRequest(reason="boot")),
    (MessageType.PORTAL_SET_COMMENTS, PortalComments(comments=[
        PeerComment(peer_id="p1", comment="ноутбук", updated_at="2026-07-22T00:00:00+00:00"),
        PeerComment(peer_id="p2", comment="phone")])),
    (MessageType.RESULT, Result(ref="m1", ok=True, generation=7)),
    (MessageType.PEER_CREATED, PeerCreated(ref="m1", generation=8, peer=PEER,
        credential="vpn://AAAL...",
        mtproto="https://t.me/proxy?server=203.0.113.7&port=443&secret=ee00")),
    (MessageType.PEER_REMOVED, PeerRemoved(ref="m1", generation=9, peer_id="p1")),
    (MessageType.STATE, StateSnapshot(generation=9, content_hash="def456", peers=[PEER],
        obfuscation=OBF, endpoint="vpn.example.com:51820", public_ip="203.0.113.7",
        server=ServerInterface(listen_port=51820, address="10.8.0.1/24",
                               client_pool="10.8.0.0/24", dns="1.1.1.1", mtu=1420,
                               public_key="SRVPUB="),
        portal_enabled=True, mtproto_enabled=True,
        awg_tools_version="3.1.20260812", awg_go_version="3.1.20260828",
        awg_protocol_version="3.1")),
    (MessageType.HEARTBEAT, Heartbeat(seq=42,
        awg=AwgStatus(service=AwgService.RUNNING, iface_up=True, listen_port=51820),
        config=ConfigStatus(generation=9, content_hash="def456"),
        peers=PeerStats(count=3, handshakes_active=2),
        sys=SysStats(load1=0.15, cpu_pct=3.2, mem_used_mb=512, mem_total_mb=2048,
                     disk_pct=41.0, uptime_s=86400))),
]


def test_roundtrip():
    for msg_type, payload in CASES:
        env = Envelope.make(msg_type, NODE, payload,
                            message_id="m1", ts="2026-06-14T00:00:00+00:00")
        raw = env.to_json()
        parsed = Envelope.parse(raw)
        assert parsed.type == msg_type, msg_type
        assert parsed.node_id == NODE
        assert parsed.v == env.v
        decoded = decode_payload(parsed)
        assert decoded == payload, f"{msg_type}: {decoded!r} != {payload!r}"


def test_state_portal_enabled_tristate():
    """``StateSnapshot.portal_enabled`` must survive as a genuine tri-state on the wire.

    ``False`` is a REPORTED "not serving" and has to reach the manager as ``False`` —
    the serde omits None-valued fields, so a bool that collapsed to a default would be
    indistinguishable from "never reported"."""
    for reported in (True, False):
        env = Envelope.make(MessageType.STATE, NODE,
                            StateSnapshot(generation=1, content_hash="h", peers=[],
                                          portal_enabled=reported))
        decoded = decode_payload(Envelope.parse(env.to_json()))
        assert decoded.portal_enabled is reported


def test_state_mtproto_enabled_tristate():
    """``StateSnapshot.mtproto_enabled`` is the same genuine tri-state as
    ``portal_enabled``: a reported ``False`` must reach the manager as ``False`` (node
    has no usable mtproto), while an absent key decodes to ``None`` ("never reported")
    so a pre-mtproto daemon doesn't get read as "off"."""
    for reported in (True, False):
        env = Envelope.make(MessageType.STATE, NODE,
                            StateSnapshot(generation=1, content_hash="h", peers=[],
                                          mtproto_enabled=reported))
        decoded = decode_payload(Envelope.parse(env.to_json()))
        assert decoded.mtproto_enabled is reported
    # pre-mtproto daemon omits the key entirely -> None, never False
    snap = from_jsonable(StateSnapshot, {"generation": 1, "content_hash": "h", "peers": []})
    assert snap.mtproto_enabled is None


def test_state_awg_versions_default_to_unknown():
    snap = from_jsonable(StateSnapshot, {"generation": 1, "content_hash": "h", "peers": []})
    assert snap.awg_tools_version is None
    assert snap.awg_go_version is None
    assert snap.awg_protocol_version is None


def test_state_from_pre_portal_daemon():
    """A daemon that predates portal reporting omits the key entirely; it must decode to
    None ("unknown"), NEVER to False — such a node may well be serving, and the manager
    must not hide a working URL. Guards the Optional[bool] choice against a future
    "simplification" to `bool = False`."""
    payload = {"generation": 1, "content_hash": "h", "peers": []}
    snap = from_jsonable(StateSnapshot, payload)
    assert snap.portal_enabled is None


def test_state_tolerates_unknown_field():
    """Forward compatibility: an OLD manager decoding a NEWER daemon's snapshot must
    drop fields it doesn't know rather than raising."""
    payload = {"generation": 1, "content_hash": "h", "peers": [],
               "portal_enabled": True, "some_future_field": {"a": 1}}
    snap = from_jsonable(StateSnapshot, payload)
    assert snap.portal_enabled is True


if __name__ == "__main__":
    test_roundtrip()
    test_state_portal_enabled_tristate()
    test_state_mtproto_enabled_tristate()
    test_state_awg_versions_default_to_unknown()
    test_state_from_pre_portal_daemon()
    test_state_tolerates_unknown_field()
    print(f"OK: {len(CASES)} message types round-tripped cleanly.")
