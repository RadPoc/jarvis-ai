"""
JARVIS — Voice Route (V0.4)

POST /voice  — accepts a raw speech transcript from the phone or client,
               runs AI planning (response, web_search, screen_analysis, or action),
               and returns the structured response.
"""

import logging
from typing import Any
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

from api.security import verify_auth_and_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Voice"])


# ---------------------------------------------------------------------------
# Request / Response schemas
# ---------------------------------------------------------------------------

class VoiceRequest(BaseModel):
    """Raw transcript from the client Speech Recognition or text input."""
    transcript: str

    @field_validator("transcript", mode="before")
    @classmethod
    def strip_transcript(cls, v: str) -> str:
        return v.strip()


class VoiceResponse(BaseModel):
    """Result of voice → AI Planner → execution pipeline (V0.4)."""
    success: bool
    transcript: str
    type: str = "action"  # response | web_search | screen_analysis | action
    mapped_action: str | None = None
    mapped_target: str | None = None
    message: str
    error: str | None = None
    actions_executed: list[dict[str, Any]] | None = None
    sources: list[dict[str, str]] | None = None
    fallback_used: bool = False
    audio_base64: str | None = None


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

@router.post("/voice", response_model=VoiceResponse, dependencies=[Depends(verify_auth_and_rate_limit)])
async def voice_command(payload: VoiceRequest, request: Request) -> JSONResponse:
    """
    Accept a speech transcript, plan it via AI Planner (with conversational,
    web search, screen vision, or Windows action dispatching), and execute.
    Synthesizes neural French audio for direct playback on iPhone/client.
    """
    from agent.tts import synthesize_speech_base64

    agent = request.app.state.agent

    logger.info(
        "Voice command received — transcript='%s' client='%s'",
        payload.transcript,
        request.client.host if request.client else "unknown",
    )

    exec_result = agent.planner.plan_and_execute(payload.transcript)

    # Synthesize neural voice audio for vocal responses
    audio_b64: str | None = None
    if exec_result.message:
        try:
            audio_b64 = await synthesize_speech_base64(exec_result.message)
        except Exception as tts_err:
            logger.warning("Failed to generate voice audio: %s", tts_err)

    return JSONResponse(
        status_code=200,
        content=VoiceResponse(
            success=exec_result.success,
            transcript=payload.transcript,
            type=exec_result.type,
            mapped_action=exec_result.first_action,
            mapped_target=exec_result.first_target,
            message=exec_result.message,
            error=exec_result.error,
            actions_executed=exec_result.actions_executed,
            sources=exec_result.sources,
            fallback_used=exec_result.fallback_used,
            audio_base64=audio_b64,
        ).model_dump(),
    )
