"""Pin the credential-portal token's wire format.

The token is a URL path segment the NODE validates and the MANAGER displays, so the two
must agree byte-for-byte or every customer URL 404s. This suite guards the canonical
implementation; each package's suite pins the SAME vector against its own vendored copy,
so a stale vendor is caught where it actually is.

Run: python -m pytest shared/tests/  (or: python shared/tests/test_portal_token.py)
No third-party deps required for the __main__ path.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from shared.contracts import portal_token  # noqa: E402

# THE canonical known-answer vector. Changing this value changes every customer's URL
# fleet-wide; it must only ever move together with a deliberate, coordinated rotation.
VECTOR_SECRET = "test-secret"
VECTOR_ACCOUNT = "alice"
VECTOR_TOKEN = "b5e537e31e1e349f7d13bc6f42a33cdc6e236917a594a50aef4dddf46bd8fb1f"


def test_known_answer():
    assert portal_token(VECTOR_SECRET, VECTOR_ACCOUNT) == VECTOR_TOKEN


def test_token_shape():
    """64 lowercase hex — the node rejects anything else before it even compares."""
    token = portal_token("s", "acct")
    assert len(token) == 64
    assert all(c in "0123456789abcdef" for c in token)


def test_secret_is_stripped():
    """Secret files usually carry a trailing newline; both sides must derive the same
    key from the same file, so surrounding whitespace can never change the token."""
    for noisy in ("test-secret\n", "  test-secret  ", "\ttest-secret\r\n"):
        assert portal_token(noisy, VECTOR_ACCOUNT) == VECTOR_TOKEN


def test_account_is_verbatim():
    """The account is hashed as-is — NOT stripped, NOT case-folded. Whitespace or case
    differences are genuinely different accounts and must yield different tokens."""
    assert portal_token(VECTOR_SECRET, " alice") != VECTOR_TOKEN
    assert portal_token(VECTOR_SECRET, "Alice") != VECTOR_TOKEN


def test_accounts_are_distinct():
    accounts = ["alice", "bob", "carol", "alice2"]
    tokens = {portal_token(VECTOR_SECRET, a) for a in accounts}
    assert len(tokens) == len(accounts)


def test_secret_separates_fleets():
    """A different fleet secret must yield a different token for the same account —
    otherwise rotating the secret would not actually invalidate old URLs."""
    assert portal_token("other-secret", VECTOR_ACCOUNT) != VECTOR_TOKEN


def test_non_ascii_account():
    """A non-ASCII account name must hash (UTF-8) rather than raise — account names are
    operator-authored free text."""
    assert len(portal_token(VECTOR_SECRET, "учётка")) == 64


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("OK: portal token format pinned.")
