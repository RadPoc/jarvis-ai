"""
JARVIS — Health & Status Routes (V0.6.1)

GET /health  — lightweight liveness probe
GET /status  — rich status including uptime, registered actions, observability & workflows
"""

import math
import re
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import config.settings as settings
from agent.tts import DEFAULT_VOICE, DEFAULT_RATE

router = APIRouter(tags=["Health"])

# Strict allowlist pattern for safe, non-secret LLM model identifiers
_SAFE_MODEL_RE = re.compile(
    r"^(?:gemini-|models/gemini-|gpt-|llama|mixtral|claude-|meta-llama/)[a-zA-Z0-9._:/-]{1,50}$",
    re.IGNORECASE,
)


def _safe_model_name(raw_model: str) -> str:
    """
    Validate that the configured model identifier is a recognized model name
    and never expose accidental API keys, tokens, or secret-like strings.
    """
    candidate = (raw_model or "").strip()
    if not candidate:
        return "unconfigured"
    if candidate in (settings.JARVIS_API_KEY, settings.JARVIS_LLM_API_KEY):
        return "redacted-invalid-model"
    if _SAFE_MODEL_RE.match(candidate):
        return candidate
    return "redacted-invalid-model"


@router.get("/health")
async def health() -> JSONResponse:
    """
    Liveness probe. Always returns 200 if the server is up.
    """
    return JSONResponse(
        content={
            "status": "ok",
            "agent": settings.AGENT_NAME,
            "version": settings.VERSION,
        }
    )


@router.get("/status")
async def status(request: Request) -> JSONResponse:
    """
    Richer status endpoint (V0.6.1).
    Includes uptime, registered actions, system observability, and quick commands.
    Guaranteed backwards compatible and never leaks secrets or token-like values.
    """
    agent = request.app.state.agent
    uptime = agent.uptime_seconds

    # Build a flat list of all targets across all actions for convenience
    all_targets: list[str] = []
    for action_name in agent.registry.registered_actions:
        all_targets.extend(agent.registry.registered_targets(action_name))

    quick_cmds = []
    if hasattr(agent, "workflows"):
        quick_cmds = [cmd["id"] for cmd in agent.workflows.list_commands()]

    return JSONResponse(
        content={
            "status": "running",
            "agent": settings.AGENT_NAME,
            "version": settings.VERSION,
            "uptime_seconds": math.floor(uptime),
            "registered_actions": agent.registry.registered_actions,
            "registered_targets": sorted(set(all_targets)),
            "capabilities": [
                "conversational_ai",
                "web_search",
                "screen_analysis",
                "neural_tts",
                "voice_barge_in",
                "quick_commands",
            ],
            "llm": {
                "provider": "gemini",
                "model": _safe_model_name(settings.JARVIS_LLM_MODEL),
                "configured": bool(settings.JARVIS_LLM_API_KEY),
            },
            "tts": {
                "engine": "edge-tts",
                "voice": DEFAULT_VOICE,
                "rate": DEFAULT_RATE,
            },
            "auth": {
                "required_for_remote": bool(settings.JARVIS_API_KEY),
                "required_for_local": settings.JARVIS_REQUIRE_AUTH_LOCAL,
                "fail_closed": True,
            },
            "network": {
                "tailscale_windows_ip": settings.TAILSCALE_WINDOWS_IP,
                "tailscale_iphone_ip": settings.TAILSCALE_IPHONE_IP,
            },
            "quick_commands": quick_cmds,
        }
    )
