"""Spec 03 section 6: one deployment asking another for its totals (GET /internal/v1/totals).

Requests carry ``X-Peer-Timestamp`` and ``X-Peer-Signature``: an HMAC-SHA256, with PEER_TOTALS_SECRET (a key only
the deployments share, never INTERNAL_SERVICE_SECRET), of "METHOD\\npath\\nquery\\ntimestamp", where query is the
parameters sorted and URL-encoded (so a changed ``from`` or ``to`` breaks the signature). A timestamp more than
300 s away from now is refused.
"""
import hashlib
import hmac
import time
from collections.abc import Iterable
from urllib.parse import urlencode

from shared.config import get_settings

MAX_SKEW_SECONDS = 300
TIMESTAMP_HEADER = "X-Peer-Timestamp"
SIGNATURE_HEADER = "X-Peer-Signature"


class PeerAuthError(Exception):
    pass


def canonical_query(params: Iterable[tuple[str, str]]) -> str:
    return urlencode(sorted(params))


def _digest(secret: str, method: str, path: str, params: Iterable[tuple[str, str]], ts: int) -> str:
    msg = f"{method.upper()}\n{path}\n{canonical_query(params)}\n{ts}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def sign(method: str, path: str, params: Iterable[tuple[str, str]], ts: int | None = None,
         secret: str | None = None) -> dict[str, str]:
    secret = secret if secret is not None else get_settings().PEER_TOTALS_SECRET
    if not secret:
        raise PeerAuthError("PEER_TOTALS_SECRET is not set")
    ts = ts if ts is not None else int(time.time())
    return {TIMESTAMP_HEADER: str(ts), SIGNATURE_HEADER: _digest(secret, method, path, params, ts)}


def verify(method: str, path: str, params: Iterable[tuple[str, str]], timestamp: str | None,
           signature: str | None) -> None:
    secret = get_settings().PEER_TOTALS_SECRET
    if not secret:
        raise PeerAuthError("no peers here")
    if not timestamp or not signature:
        raise PeerAuthError("missing signature")
    try:
        ts = int(timestamp)
    except ValueError:
        raise PeerAuthError("bad timestamp") from None
    if abs(time.time() - ts) > MAX_SKEW_SECONDS:
        raise PeerAuthError("stale signature")
    if not hmac.compare_digest(_digest(secret, method, path, params, ts), signature):
        raise PeerAuthError("bad signature")
