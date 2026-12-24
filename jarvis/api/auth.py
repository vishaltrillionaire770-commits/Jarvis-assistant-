"""
API key authentication (requirement #13: "Bind the local API to localhost
by default. Require authentication before exposing it to another device or
network.").

Behavior:
  - If JARVIS_API_KEY is unset AND the server is bound to localhost/127.0.0.1,
    requests are allowed without a key (convenient local dev default).
  - If JARVIS_API_KEY is set, every request (local or remote) must send it
    as `X-API-Key`.
  - If JARVIS_ALLOW_REMOTE is true but no key is set, the server refuses to
    start at all (see config.Settings.validate_for_server + run.py), so it
    is impossible to accidentally expose JARVIS to a network with no auth.
"""
from __future__ import annotations

from fastapi import Header, HTTPException, status

from ..config import settings


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if not settings.api_key:
        return  # no key configured: fine, as long as we're only on localhost
    if x_api_key != settings.api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing X-API-Key header")
