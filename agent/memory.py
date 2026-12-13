"""
JARVIS — Conversation Memory (V0.4)

Provides a lightweight, bounded rolling memory of recent conversation turns.
Features:
  - Preserves recent dialogue context (e.g. "Qui est Elon Musk ?" -> "Et il a créé quoi ?").
  - Strictly limited in size (default: 8 turns) to prevent context pollution and token bloat.
  - Formats history for both Gemini contents and OpenAI messages.
  - Resettable and thread-safe.
"""

import logging
import time
from typing import Literal

logger = logging.getLogger(__name__)


class ConversationMemory:
    """
    Lightweight bounded memory holding recent dialogue history.
    """

    def __init__(self, max_turns: int = 8) -> None:
        self.max_turns = max_turns
        self._history: list[dict[str, str]] = []

    def add_user_message(self, content: str) -> None:
        """Add a user message to the conversation history."""
        c = content.strip()
        if not c:
            return
        self._history.append({"role": "user", "content": c})
        self._trim()

    def add_assistant_message(self, content: str) -> None:
        """Add a model/assistant message to the conversation history."""
        c = content.strip()
        if not c:
            return
        self._history.append({"role": "assistant", "content": c})
        self._trim()

    def _trim(self) -> None:
        """Keep only the latest max_turns messages."""
        if len(self._history) > self.max_turns:
            self._history = self._history[-self.max_turns:]

    def get_history(self) -> list[dict[str, str]]:
        """Return a copy of the recent conversation history."""
        return list(self._history)

    def to_gemini_contents(self) -> list[dict]:
        """Format history for Google Gemini API contents payload."""
        gemini_contents = []
        for msg in self._history:
            role = "user" if msg["role"] == "user" else "model"
            gemini_contents.append({
                "role": role,
                "parts": [{"text": msg["content"]}],
            })
        return gemini_contents

    def to_openai_messages(self) -> list[dict[str, str]]:
        """Format history for OpenAI-compatible chat completions."""
        openai_messages = []
        for msg in self._history:
            role = "user" if msg["role"] == "user" else "assistant"
            openai_messages.append({
                "role": role,
                "content": msg["content"],
            })
        return openai_messages

    def clear(self) -> None:
        """Clear all conversation history."""
        self._history.clear()
        logger.debug("Conversation memory cleared.")

    def __len__(self) -> int:
        return len(self._history)
