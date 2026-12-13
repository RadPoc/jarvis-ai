"""
JARVIS — Command Routes (V0.1)

POST /command  — dispatches a validated action to the ActionRegistry
"""

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from typing import Any
from pydantic import BaseModel, Field, field_validator

from api.security import verify_auth_and_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Commands"])


# ---------------------------------------------------------------------------
# Request / Response schemas  (Pydantic v2)
# ---------------------------------------------------------------------------

class CommandRequest(BaseModel):
    """Payload sent by the client to trigger an action."""
    action: str
    target: str
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("action", "target", mode="before")
    @classmethod
    def strip_and_lower(cls, v: str) -> str:
        return str(v).strip().lower()


class CommandResponse(BaseModel):
    """Structured response returned for every command attempt."""
    success: bool
    action: str
    target: str
    message: str
    error: str | None = None
    allowed_targets: list[str] | None = None


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

@router.post("/command", response_model=CommandResponse, dependencies=[Depends(verify_auth_and_rate_limit)])
async def command(payload: CommandRequest, request: Request) -> JSONResponse:
    """
    Execute an allowlisted action.

    The client supplies:
        { "action": "open_app", "target": "spotify" }

    The server validates the action name and target against the ActionRegistry
    allowlist before any system call is made.
    """
    agent = request.app.state.agent

    logger.info(
        "Received command — action='%s' target='%s' params=%s client='%s'",
        payload.action,
        payload.target,
        payload.params,
        request.client.host if request.client else "unknown",
    )

    result = agent.registry.dispatch(payload.action, payload.target, **payload.params)

    # Build allowed_targets hint for error responses
    allowed: list[str] | None = None
    if not result.success:
        allowed = agent.registry.registered_targets(payload.action) or None

    response_body = CommandResponse(
        success=result.success,
        action=payload.action,
        target=payload.target,
        message=result.message,
        error=result.error,
        allowed_targets=allowed,
    )

    status_code = 200 if result.success else 400
    return JSONResponse(content=response_body.model_dump(exclude_none=False), status_code=status_code)
