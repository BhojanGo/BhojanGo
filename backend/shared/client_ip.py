"""The client's address, for rate limits and request logs.

Behind a platform proxy the socket's peer is the proxy, so every user would share
one address (and one sign-in or OTP rate limit). Where the proxy puts the client's
address in a header it also replaces whatever a client sent in it (e.g. X-Real-IP);
set CLIENT_IP_HEADER to that header per environment (each deployment sets its own:
docs/launch/aws-plan.md). Unset (local, tests): the socket's peer.
Only set it where the app is reachable through that proxy alone.
"""
from starlette.requests import Request

from shared.config import get_settings


def client_ip(request: Request) -> str:
    header = get_settings().CLIENT_IP_HEADER
    if header:
        value = request.headers.get(header, "").split(",")[0].strip()
        if value:
            return value
    return request.client.host if request.client else "unknown"
