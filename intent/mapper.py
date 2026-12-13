"""
JARVIS — Deterministic Intent Mapper (V0.2)

Converts a natural-language transcript (after wake-word stripping) into a
structured { action, target } command WITHOUT using an LLM.

Design principles:
  - Purely deterministic — no network calls, no AI.
  - Supports French and English.
  - Returns None if the transcript does not match any known intent.
    The caller must treat None as "unrecognised command" — never fall back
    to arbitrary shell execution.
  - The target output is always validated against the ACTION_PATTERNS table,
    so only explicitly listed targets can ever be produced.

Extending:
  - Add new intents by adding entries to ACTION_PATTERNS.
  - Add new trigger phrases by extending the "triggers" list for an existing
    intent.
  - When an LLM planner is added in a future version, it will slot in here
    as a fallback after deterministic matching fails.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MappedIntent:
    """A successfully mapped intent ready for dispatch."""
    action: str
    target: str


# ---------------------------------------------------------------------------
# Pattern table
#
# Each entry maps a set of trigger phrases (substrings, case-insensitive)
# to a structured action + target.
#
# Rules:
#  - Phrases are matched with simple substring / word-boundary checks.
#  - Earlier entries take priority (first match wins).
#  - Keep French and English entries together for the same intent.
# ---------------------------------------------------------------------------

_ACTION_PATTERNS: list[dict] = [
    # ---- Spotify -----------------------------------------------------------
    {
        "action": "open_app",
        "target": "spotify",
        "triggers": [
            "spotify",
            "spotiffy",   # common misspelling / STT error
            "spotif",
        ],
    },
    # ---- Chrome / Edge (Chrome not installed → Edge is the browser on this machine) -----
    {
        "action": "open_app",
        "target": "chrome",
        "triggers": [
            "chrome",
            "google chrome",
            "navigateur",     # FR: browser (generic)
            "browser",
            "edge",           # Microsoft Edge — resolves to same exe as "chrome" target
            "microsoft edge",
        ],
    },
    # ---- Notepad -----------------------------------------------------------
    {
        "action": "open_app",
        "target": "notepad",
        "triggers": [
            "notepad",
            "note pad",
            "bloc-notes",          # FR
            "bloc notes",          # FR
            "éditeur de texte",    # FR: text editor
        ],
    },
    # ---- Calculator --------------------------------------------------------
    {
        "action": "open_app",
        "target": "calculator",
        "triggers": [
            "calculator",
            "calcul",       # FR prefix — covers "calculatrice", "calculette"
            "calc",
        ],
    },
    # ---- Opera -------------------------------------------------------------
    {
        "action": "open_app",
        "target": "opera",
        "triggers": [
            "opera",
            "opéra",
            "navigateur opera",
            "navigateur opéra",
        ],
    },
    # ---- System Lock -------------------------------------------------------
    {
        "action": "system_lock",
        "target": "",
        "triggers": [
            "verrouille le pc",
            "verrouiller le pc",
            "verrouille l'ordinateur",
            "verrouille lordinateur",
            "verrouille ma session",
            "verrouille la session",
            "verrouille",
            "verrouiller",
            "verrouillage",
            "lock the pc",
            "lock pc",
            "lock workstation",
            "lock screen",
            "lock",
        ],
    },
    # ---- System Sleep ------------------------------------------------------
    {
        "action": "system_sleep",
        "target": "",
        "triggers": [
            "mets le pc en veille",
            "mets en veille le pc",
            "mets en veille l'ordinateur",
            "mets en veille lordinateur",
            "mets en veille",
            "mettre en veille",
            "mise en veille",
            "passe en veille",
            "passer en veille",
            "mode veille",
            "en veille",
            "sleep the pc",
            "sleep mode",
            "put pc to sleep",
            "suspend the pc",
        ],
    },
]


# Pre-compile trigger patterns for performance.
#
# Two matching strategies:
#   - Exact phrases (e.g. "google chrome")  → require word boundaries on both sides
#   - Prefix triggers (e.g. "calcul")       → match at start-of-word, any suffix allowed
#     This lets "calcul" match "calculatrice", "calculette", "calculator", etc.
#
# A trigger is treated as a PREFIX trigger when it is a single token with no
# spaces.  Multi-word triggers always require exact boundaries.
_COMPILED: list[tuple[re.Pattern, str, str]] = []
for _entry in _ACTION_PATTERNS:
    for _phrase in _entry["triggers"]:
        _esc = re.escape(_phrase)
        if " " in _phrase:
            # Multi-word: require space/boundary on both sides
            _pat_str = r"(?:^|[\s,.\-])" + _esc + r"(?=[\s,.\-]|$)"
        else:
            # Single token: match at start-of-word, allow any suffix (prefix match)
            _pat_str = r"(?:^|[\s,.\-])" + _esc + r"(?=\w*(?:[\s,.\-]|$))"
        _pattern = re.compile(_pat_str, re.IGNORECASE | re.UNICODE)
        _COMPILED.append((_pattern, _entry["action"], _entry["target"]))


# ---------------------------------------------------------------------------
# Wake-word stripping
# ---------------------------------------------------------------------------

_WAKE_WORDS = re.compile(
    r"^(?:hey\s+)?jarvis[,\s]+",
    re.IGNORECASE | re.UNICODE,
)

_OPEN_VERBS = re.compile(
    r"^(?:"
    r"open|ouvre|ouvrir|lance|lancer|démarre|démarrer|start"
    r")\s+",
    re.IGNORECASE | re.UNICODE,
)


def strip_wake_word(transcript: str) -> str:
    """Remove leading wake-word prefix if present."""
    return _WAKE_WORDS.sub("", transcript.strip()).strip()


def strip_open_verb(text: str) -> str:
    """Remove leading open/launch verb to isolate the target name."""
    return _OPEN_VERBS.sub("", text.strip()).strip()


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def map_intent(transcript: str) -> MappedIntent | None:
    """
    Map a raw transcript to a structured intent.

    The transcript may still contain the wake-word prefix — this function
    strips it automatically.

    Returns:
        MappedIntent if a known intent is matched.
        None if the transcript is unrecognised (caller must handle gracefully).
    """
    if not transcript or not transcript.strip():
        return None

    # Strip wake word if present (idempotent if already stripped)
    cleaned = strip_wake_word(transcript)
    logger.debug("Intent mapping: raw='%s' cleaned='%s'", transcript, cleaned)

    # Try matching against all compiled patterns
    # We match against the full cleaned text so multi-word phrases work
    for pattern, action, target in _COMPILED:
        if pattern.search(" " + cleaned + " "):  # pad to allow boundary match at edges
            logger.info(
                "Intent matched: transcript='%s' → action='%s' target='%s'",
                transcript, action, target,
            )
            return MappedIntent(action=action, target=target)

    logger.info("No intent matched for transcript: '%s'", transcript)
    return None
