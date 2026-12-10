"""Credential-portal access token — the ONE implementation, shared by both sides.

The customer-facing portal URL is ``http://<node_ip>/portal/<token>``: the NODE serves
the page and validates the token, while the MANAGER computes the identical token to show
the operator each account's URL. The token is therefore a WIRE FORMAT — a URL path
segment two independently-deployed services must agree on byte-for-byte — which is why it
lives here rather than in either package.

**Any drift between the two sides breaks every customer URL**, silently and fleet-wide
(the node simply 404s a token it can't match). This module exists so drift is impossible
by construction: both packages vendor ``shared/contracts`` and import this function; the
known-answer vector is pinned in all three test suites so a STALE vendored copy fails in
the package that carries it.

SECURITY: the token is the ONLY access control on a page that carries the client PRIVATE
KEY over plain HTTP. Whoever holds the fleet secret can compute any account's token, so
the secret lives in a 0600 file on every host, never in an INI.
"""
from __future__ import annotations

import hashlib
import hmac

__all__ = ["portal_token"]


def portal_token(secret: str, account: str) -> str:
    """The per-account access token: ``HMAC-SHA256(secret, account)`` as 64 lowercase
    hex chars.

    ``secret`` is the SHARED fleet portal secret, ``.strip()``-ped here because secret
    files usually carry a trailing newline and both sides must agree on the exact key
    bytes. ``account`` is the account identity hashed VERBATIM — on the node that is the
    peer conf-marker's account name, and on the manager it is ``user_accounts.identity``
    (NOT ``account_id``); hashing the wrong one yields a token no node will ever match.
    """
    return hmac.new(secret.strip().encode("utf-8"),
                    account.encode("utf-8"), hashlib.sha256).hexdigest()
