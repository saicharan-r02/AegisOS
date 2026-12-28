"""Restrict repository writes to authenticated or direct loopback requests."""

from __future__ import annotations

import hmac
import os
import threading
import time
from typing import Literal

from fastapi import HTTPException, Request

API_TOKEN_ENV = "AEGIS_API_TOKEN"
EXECUTE_TOKEN_ENV = "AEGIS_PR_PILOT_TOKEN"
TOKEN_HEADER = "X-Aegis-Token"

ExecuteMode = Literal["token", "local", "disabled"]

_LOOPBACK_CLIENTS = frozenset({"127.0.0.1", "::1"})
_LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})
_PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "forwarded", "x-real-ip")


ANALYZE_LIMIT_ENV = "AEGIS_PR_PILOT_ANALYZE_PER_MINUTE"
_DEFAULT_ANALYZE_LIMIT = 20
_WINDOW_SECONDS = 60.0
_analyze_hits: dict[str, list[float]] = {}
_analyze_lock = threading.Lock()


def _analyze_limit() -> int:
    raw = os.getenv(ANALYZE_LIMIT_ENV, "").strip()
    try:
        return int(raw) if raw else _DEFAULT_ANALYZE_LIMIT
    except ValueError:
        return _DEFAULT_ANALYZE_LIMIT


def reset_analyze_limit() -> None:
    with _analyze_lock:
        _analyze_hits.clear()


def limit_analyze(request: Request, now: float | None = None) -> None:
    """Limit analysis by client IP; proxies share a limit and 0 disables it."""
    limit = _analyze_limit()
    if limit <= 0:
        return
    moment = time.monotonic() if now is None else now
    client = request.client.host if request.client else "unknown"
    with _analyze_lock:
        for key in list(_analyze_hits):
            recent = [hit for hit in _analyze_hits[key] if moment - hit < _WINDOW_SECONDS]
            if recent:
                _analyze_hits[key] = recent
            else:
                del _analyze_hits[key]
        hits = _analyze_hits.setdefault(client, [])
        if len(hits) >= limit:
            wait = max(1, int(_WINDOW_SECONDS - (moment - hits[0])) + 1)
            raise HTTPException(
                status_code=429,
                detail=f"Too many analyses in a row. Try again in {wait} seconds.",
                headers={"Retry-After": str(wait)},
            )
        hits.append(moment)


def token_matches(provided: str | None, expected: str) -> bool:
    """Compare tokens in constant time and reject empty values."""
    if not provided or not expected:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def is_local_request(request: Request) -> bool:
    """Check the loopback host and client IP without trusting proxy headers."""
    if request.client is None or request.client.host not in _LOOPBACK_CLIENTS:
        return False
    if any(header in request.headers for header in _PROXY_HEADERS):
        return False
    return (request.url.hostname or "") in _LOCAL_HOSTNAMES


def execute_mode(request: Request) -> ExecuteMode:
    if os.getenv(API_TOKEN_ENV, "").strip() or os.getenv(EXECUTE_TOKEN_ENV, "").strip():
        return "token"
    return "local" if is_local_request(request) else "disabled"


def authorize_execute(request: Request) -> None:
    if os.getenv(API_TOKEN_ENV, "").strip():
        return  # The /api middleware already checked this token.
    expected = os.getenv(EXECUTE_TOKEN_ENV, "").strip()
    if expected:
        if not token_matches(request.headers.get(TOKEN_HEADER), expected):
            raise HTTPException(status_code=401, detail="A valid access token is required to run the fix.")
        return
    if not is_local_request(request):
        raise HTTPException(
            status_code=403,
            detail=(
                "Running fixes is disabled on this server. Set AEGIS_PR_PILOT_TOKEN to enable it "
                "for people who have the token."
            ),
        )
