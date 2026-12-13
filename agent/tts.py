"""
JARVIS — Neural Text-to-Speech (TTS) Module V0.4.2.

Provides fast, high-quality French speech synthesis using Microsoft Edge Neural TTS.
Voice: fr-FR-HenriNeural at rate=-8%, pitch=-2Hz for natural, unhurried French speech.
Returns base64-encoded MP3 audio that plays natively on iOS Safari, Android, and Desktop.
Falls back gracefully if edge-tts is unavailable or the network fails.
"""

from __future__ import annotations

import base64
import logging
import re
from typing import Final

logger = logging.getLogger(__name__)

# ── Voice configuration ────────────────────────────────────────────────────────
DEFAULT_VOICE: Final[str] = "fr-FR-HenriNeural"
DEFAULT_RATE: Final[str] = "-8%"    # Slightly slower than neutral for natural cadence
DEFAULT_PITCH: Final[str] = "-2Hz"  # Slightly lower pitch, less robotic
MAX_SPEECH_CHARS: Final[int] = 650  # Safety cap; longer texts get trimmed at a sentence boundary


# ── Text cleaning ──────────────────────────────────────────────────────────────

def clean_text_for_speech(text: str) -> str:
    """
    Produce clean, speakable French text from a raw JARVIS response.

    Transformations applied (in order):
      1. Strip HTML tags
      2. Markdown links [title](url)  → title
      3. Raw URLs → suppressed (replace with nothing, punctuation cleans up)
      4. Inline code / code fences → suppressed
      5. Bold / italic markers (* _ ` # ~ ^)
      6. Bullet / numbered list items → sentence-friendly form (". Point.")
      7. Emojis and non-printable characters → removed
      8. Excessive punctuation / whitespace → normalised
      9. Ellipsis at end of truncated TTS → natural ending
    """
    if not text:
        return ""

    s = text

    # 1. HTML tags
    s = re.sub(r"<[^>]+>", " ", s)

    # 2. Markdown links [title](url) → title
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)

    # 3. Bare URLs (http/https) — remove completely
    s = re.sub(r"https?://\S+", "", s)

    # 4. Code fences  ```...```  or inline `code`
    s = re.sub(r"```[\s\S]*?```", "", s)
    s = re.sub(r"`[^`]*`", "", s)

    # 5. Markdown bold/italic/heading markers
    s = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", s)  # bold/italic content preserved
    s = re.sub(r"_{1,3}([^_]+)_{1,3}", r"\1", s)
    s = re.sub(r"^#{1,6}\s+", "", s, flags=re.MULTILINE)  # headings
    s = re.sub(r"[`~^]", "", s)

    # 6. Bullet/numbered list items → sentences
    #    "- item" or "* item" or "1. item" → ". item"
    s = re.sub(r"(?m)^[ \t]*[-*•]\s+", ". ", s)
    s = re.sub(r"(?m)^[ \t]*\d+[.)]\s+", ". ", s)

    # 7. Emojis (broad unicode ranges)
    emoji_pattern = re.compile(
        "["
        "\U0001F300-\U0001F9FF"   # Misc symbols, emoticons, transport, etc.
        "\U00002600-\U000027BF"   # Misc symbols & dingbats
        "\U0000FE00-\U0000FEFF"   # Variation selectors
        "\U00002000-\U0000206F"   # General punctuation (zero-width etc.)
        "\U0001FA00-\U0001FFFF"   # Supplemental symbols
        "]+",
        flags=re.UNICODE,
    )
    s = emoji_pattern.sub("", s)

    # 8. Non-printable / control characters (but keep \n for sentence detection)
    s = re.sub(r"[^\x20-\x7E\u00C0-\u024F\u1E00-\u1EFF\n]", " ", s)

    # 9. Collapse multiple newlines → period (sentence boundary)
    s = re.sub(r"\n{2,}", ". ", s)
    s = re.sub(r"\n", " ", s)

    # 10. Multiple consecutive dots / dashes / colons
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"-{2,}", " ", s)
    s = re.sub(r":{2,}", ":", s)

    # 11. Stray punctuation left by removals (e.g. "  ,  " or " . . ")
    s = re.sub(r"\s+([,;:!?.])", r"\1", s)
    s = re.sub(r"([.!?])\s*\1+", r"\1", s)  # duplicate terminal punctuation

    # 12. Normalise whitespace
    s = re.sub(r"[ \t]+", " ", s).strip()

    # 13. Leading dots/commas from list conversion artefacts
    s = re.sub(r"^[.,;:\s]+", "", s)
    s = s.strip()

    return s


def _trim_to_sentence(text: str, max_chars: int) -> str:
    """
    Trim `text` to at most `max_chars` characters, ending at a sentence boundary
    (period, exclamation, question mark) to avoid cutting mid-sentence.
    If no sentence boundary is found within the limit, hard-trim with '…'.
    """
    if len(text) <= max_chars:
        return text

    window = text[:max_chars]
    # Search backwards for a sentence-ending punctuation
    for i in range(len(window) - 1, max(0, len(window) - 120), -1):
        if window[i] in ".!?":
            return window[: i + 1]

    return window + "…"


# ── Speech synthesis ────────────────────────────────────────────────────────────

async def synthesize_speech_base64(
    text: str,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    pitch: str = DEFAULT_PITCH,
) -> str | None:
    """
    Synthesises French speech from text using Microsoft Edge Neural TTS.

    Args:
        text:  Raw text (may contain markdown, URLs, emojis).
        voice: Edge TTS voice name (default: fr-FR-HenriNeural).
        rate:  Speaking rate adjustment (default: -8%).
        pitch: Pitch adjustment in Hz (default: -2Hz).

    Returns:
        Base64-encoded MP3 bytes string, or None on failure / empty input.
    """
    cleaned = clean_text_for_speech(text)
    if not cleaned or len(cleaned) < 2:
        logger.debug("TTS skipped: cleaned text is empty.")
        return None

    # Trim at sentence boundary if too long
    cleaned = _trim_to_sentence(cleaned, MAX_SPEECH_CHARS)

    import edge_tts  # Lazy import — not required for non-TTS paths

    for attempt in range(2):
        try:
            communicate = edge_tts.Communicate(cleaned, voice=voice, rate=rate, pitch=pitch)
            audio_chunks: list[bytes] = []

            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    audio_chunks.append(chunk["data"])

            if not audio_chunks:
                logger.warning("TTS returned no audio chunks for text: %.60s…", cleaned)
                return None

            raw_audio = b"".join(audio_chunks)
            logger.debug(
                "TTS generated %d bytes for %.40s… (voice=%s rate=%s pitch=%s)",
                len(raw_audio), cleaned, voice, rate, pitch,
            )
            return base64.b64encode(raw_audio).decode("ascii")

        except Exception as exc:
            if attempt == 0:
                import asyncio
                await asyncio.sleep(0.3)
                continue
            logger.warning("Neural TTS synthesis failed (client fallback active): %s", exc)
            return None
