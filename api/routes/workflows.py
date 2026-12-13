"""
JARVIS — Quick Commands & Workflows API Routes (V0.6)

Exposes predefined deterministic workflows for remote and local execution.
Protected by API token authentication and rate limiting.
"""

import logging
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from api.security import verify_auth_and_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/quick-commands", tags=["Quick Commands"])


class QuickCommandItem(BaseModel):
    id: str
    name: str
    description: str
    icon: str
    steps_count: int
    steps: List[str]


class QuickCommandsListResponse(BaseModel):
    success: bool = True
    commands: List[QuickCommandItem]


class WorkflowStepExecution(BaseModel):
    action: str
    target: str
    description: str
    success: bool
    message: str
    error: Optional[str] = None


class WorkflowExecutionResponse(BaseModel):
    success: bool
    command_id: str
    name: Optional[str] = None
    message: str
    steps_executed: List[WorkflowStepExecution]


@router.get("", response_model=QuickCommandsListResponse)
async def list_quick_commands(request: Request) -> JSONResponse:
    """
    List all available quick commands and workflows.
    Publicly inspectable so the mobile HUD can dynamically render buttons.
    """
    agent = request.app.state.agent
    commands = agent.workflows.list_commands()
    return JSONResponse(
        content={
            "success": True,
            "commands": commands,
        }
    )


@router.post(
    "/{command_id}",
    response_model=WorkflowExecutionResponse,
    dependencies=[Depends(verify_auth_and_rate_limit)],
)
async def execute_quick_command(command_id: str, request: Request) -> JSONResponse:
    """
    Execute a predefined workflow deterministically by command_id.
    Requires authentication token on remote connections and respects rate limits.
    """
    agent = request.app.state.agent
    command_id = command_id.strip().lower()

    cmd = agent.workflows.get_command(command_id)
    if not cmd:
        logger.warning(
            "Quick command '%s' not found for client '%s'",
            command_id,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=404,
            detail=f"Commande rapide '{command_id}' introuvable.",
        )

    logger.info(
        "Dispatching quick command '%s' for client '%s'",
        command_id,
        request.client.host if request.client else "unknown",
    )
    result = agent.workflows.execute(command_id)
    status_code = 200 if result.get("success") else 500

    return JSONResponse(
        status_code=status_code,
        content=result,
    )
