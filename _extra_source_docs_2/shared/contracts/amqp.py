"""RabbitMQ topology: exchange names, routing keys, queue names.

Single source of truth so the backend and the daemon agree on names. See
ARCHITECTURE.md sec. 3.
"""

# Exchanges (all topic)
EX_COMMANDS = "fleet.commands"     # manager -> daemon
EX_HEARTBEAT = "fleet.heartbeat"   # daemon -> manager, 1 Hz, transient
EX_EVENTS = "fleet.events"         # daemon -> manager, occasional, durable
EX_REPLIES = "fleet.replies"       # daemon -> manager, RPC replies, transient

# Broadcast routing key on EX_COMMANDS
RK_ALL = "node.all"

# Manager-side queues (bind these on the managing server)
Q_HEARTBEAT = "hb.in"              # bind EX_HEARTBEAT with BIND_HEARTBEAT
Q_EVENTS = "events.in"            # bind EX_EVENTS with BIND_EVENTS
BIND_HEARTBEAT = "hb.#"
BIND_EVENTS = "event.#"
# The manager binds its (exclusive, per-connection) RPC reply queue to EX_REPLIES
# with this pattern, catching every node's replies; it correlates by correlation_id.
BIND_REPLIES = "reply.#"


def cmd_rk(node_id: str) -> str:
    """Routing key to address a single node's command queue."""
    return f"node.{node_id}"


def cmd_queue(node_id: str) -> str:
    """Per-node command queue name (durable; bound to cmd_rk + RK_ALL)."""
    return f"cmd.{node_id}"


def hb_rk(node_id: str) -> str:
    return f"hb.{node_id}"


def event_rk(node_id: str, event_type: str) -> str:
    return f"event.{node_id}.{event_type}"


def reply_rk(node_id: str, corr_id: str) -> str:
    """Routing key for an RPC reply on EX_REPLIES. The node id is the first segment
    so a node's topic-write permission (`reply.<node_id>.*`) lets it publish ONLY
    replies tagged with its own id — it can never reach a command queue, the events
    queue, or another node (deploy/rabbitmq/set-node-permissions.sh). `corr_id` (the
    command's envelope id) just keeps each reply key unique; the manager correlates
    on the message's `correlation_id`, not the key."""
    return f"reply.{node_id}.{corr_id}"
