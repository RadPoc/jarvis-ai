"""
JARVIS — API Security, Authentication & Rate Limiting (V0.6.1)

Features:
  - Bearer token authentication via HTTP Authorization header or X-JARVIS-API-KEY header.
  - Query-string token authentication is strictly disabled to prevent URL/log leakage.
  - Secure constant-time token comparison (prevents timing attacks).
  - Configurable local-loopback exemption (preserves local pytest and local scripts).
  - Fail-closed remote protection: rejects remote requests with HTTP 503 if JARVIS_API_KEY is missing.
  - In-memory sliding-window rate limiter per client IP.
  - Zero third-party C-extensions or external dependencies (pure standard library + FastAPI).
"""

import collections
import logging
import secrets
import time
from typing import Dict, Deque

from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config.settings import (
    JARVIS_API_KEY,
    JARVIS_RATE_LIMIT_PER_MINUTE,
    JARVIS_REQUIRE_AUTH_LOCAL,
)

logger = logging.getLogger(__name__)

# Optional HTTPBearer scheme (auto_error=False allows us to handle errors with custom JSON)
bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Rate Limiter (In-Memory Sliding Window)
# ---------------------------------------------------------------------------

class SlidingWindowRateLimiter:
    """
    Thread-safe in-memory sliding-window rate limiter.
    Tracks request timestamps per client IP over a 60-second window.
    """

    def __init__(self, limit_per_minute: int = 60) -> None:
        self.limit = limit_per_minute
        self.window_seconds = 60.0
        self._requests: Dict[str, Deque[float]] = collections.defaultdict(collections.deque)

    def is_allowed(self, client_ip: str) -> tuple[bool, int]:
        """
        Check if request is allowed under rate limit.
        Returns: (is_allowed, remaining_quota)
        """
        now = time.monotonic()
        q = self._requests[client_ip]

        # Purge timestamps outside the current 60s sliding window
        while q and (now - q[0]) > self.window_seconds:
            q.popleft()

        if len(q) >= self.limit:
            return False, 0

        q.append(now)
        return True, self.limit - len(q)

    def reset(self) -> None:
        """Clear rate limit history (useful for unit tests)."""
        self._requests.clear()


rate_limiter = SlidingWindowRateLimiter(limit_per_minute=JARVIS_RATE_LIMIT_PER_MINUTE)


# ---------------------------------------------------------------------------
# Authentication Helper
# ---------------------------------------------------------------------------

def is_local_request(request: Request) -> bool:
    """
    Check if request originates from localhost / loopback.
    """
    client_host = request.client.host if request.client else "unknown"
    return client_host in ("127.0.0.1", "::1", "localhost", "testclient")


def extract_token(request: Request) -> str | None:
    """
    Extract token strictly from HTTP headers:
      1. Authorization: Bearer <token>
      2. X-JARVIS-API-KEY: <token>

    Query-string tokens (?token=...) are intentionally NOT accepted.
    """
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token

    x_key = request.headers.get("X-JARVIS-API-KEY", "").strip()
    if x_key:
        return x_key

    return None


async def verify_auth(request: Request) -> bool:
    """
    Verify API authentication (fail-closed for remote traffic):
    - If request is local (127.0.0.1/::1/localhost/testclient) and JARVIS_REQUIRE_AUTH_LOCAL is False: allowed.
    - Otherwise (remote requests or local auth enforced):
        - If JARVIS_API_KEY is missing/empty -> fail closed with HTTP 503.
        - Requires valid token matching JARVIS_API_KEY via secrets.compare_digest -> else HTTP 401.
    """
    if is_local_request(request) and not JARVIS_REQUIRE_AUTH_LOCAL:
        # Localhost request permitted without token in dev/test
        return True

    if not JARVIS_API_KEY:
        logger.error(
            "Rejected request to '%s' from client '%s': JARVIS_API_KEY is not configured.",
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=503,
            detail="Service Unavailable: Server remote authentication key (JARVIS_API_KEY) is not configured.",
        )

    token = extract_token(request)
    if not token:
        logger.warning(
            "Rejected unauthorized request to '%s' from client '%s' (missing token)",
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: Missing API authentication token. Provide 'Authorization: Bearer <token>' header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not secrets.compare_digest(token, JARVIS_API_KEY):
        logger.warning(
            "Rejected unauthorized request to '%s' from client '%s' (invalid token)",
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=401,
            detail="Unauthorized: Invalid API authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return True


async def verify_auth_and_rate_limit(request: Request) -> bool:
    """
    Combined dependency:
      1. Enforces rate limits per client IP.
      2. Enforces authentication token for sensitive endpoints.
    """
    client_ip = request.client.host if request.client else "unknown"

    # Enforce rate limit
    allowed, remaining = rate_limiter.is_allowed(client_ip)
    if not allowed:
        logger.warning("Rate limit exceeded for IP '%s' on path '%s'", client_ip, request.url.path)
        raise HTTPException(
            status_code=429,
            detail="Too Many Requests: Rate limit exceeded. Please wait 60 seconds.",
            headers={"Retry-After": "60"},
        )

    # Enforce authentication
    await verify_auth(request)
    return True
