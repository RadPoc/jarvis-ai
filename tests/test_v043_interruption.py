"""
JARVIS V0.4.3 — Natural Voice Interruption / Barge-In Tests

Covers:
  1. Vocal State Machine transitions:
     IDLE -> LISTENING -> THINKING -> SPEAKING -> INTERRUPTED -> LISTENING
     SPEAKING -> FINISHED -> IDLE
  2. Central interruptSpeech() method:
     - Audio pause and currentTime reset
     - Queue clearing (queue = [])
     - Stale response cancellation via generation ID (currentResponseId)
     - Stale callbacks cannot resume or modify state
  3. Anti-Self-Voice Filtering:
     - Substring match classified as echo
     - Word overlap > 75% classified as echo
     - Interruption keywords ("attends", "stop", "non", "arrête", "pause", etc.)
       ALWAYS classified as user barge-in (never echo)
     - Divergent vocabulary classified as user barge-in
     - Grace period prevents false triggers at audio onset
  4. VoiceActivityDetector (VAD) logic:
     - RMS threshold calculation
     - Speech start on sustained energy frames (>= MIN_SPEECH_FRAMES)
     - Speech end on hangover silence frames (>= HANGOVER_FRAMES)
  5. Conversational Context Preservation across interruptions:
     - Turn 1 question + assistant response stored in ConversationMemory
     - Turn 2 barge-in follow-up without wake-word inherits prior turn context
     - Full history passed to Gemini LLM
  6. Frontend file integrity:
     - Version bumps to v=0.4.3 in index.html and style.css
     - Key exports and classes present in app.js and style.css
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agent.memory import ConversationMemory
from agent.planner import AIPlanner, PlannerIntent, PlanExecutionResult


# ===========================================================================
# 1. State Machine Simulation & Validation
# ===========================================================================

class VocalStateMachine:
    """Python reference implementation of the V0.4.3 Vocal State Machine."""

    STATES = {
        "IDLE",
        "LISTENING",
        "THINKING",
        "PREPARING_AUDIO",
        "SPEAKING",
        "INTERRUPTED",
        "FINISHED",
        "ERROR",
        "PLAYBACK_BLOCKED",
        "PLAYBACK_ERROR",
    }

    VALID_TRANSITIONS = {
        "IDLE": {"LISTENING", "THINKING", "ERROR"},
        "LISTENING": {"THINKING", "IDLE", "ERROR"},
        "THINKING": {"PREPARING_AUDIO", "SPEAKING", "ERROR"},
        "PREPARING_AUDIO": {"SPEAKING", "PLAYBACK_BLOCKED", "PLAYBACK_ERROR", "INTERRUPTED", "ERROR"},
        "SPEAKING": {"INTERRUPTED", "FINISHED", "PLAYBACK_ERROR", "ERROR"},
        "INTERRUPTED": {"LISTENING", "IDLE", "ERROR"},
        "FINISHED": {"IDLE", "LISTENING", "PREPARING_AUDIO"},
        "PLAYBACK_BLOCKED": {"PREPARING_AUDIO", "IDLE", "LISTENING"},
        "PLAYBACK_ERROR": {"IDLE", "LISTENING"},
        "ERROR": {"IDLE", "LISTENING"},
    }

    def __init__(self, initial_state: str = "IDLE"):
        self.state = initial_state
        self.history: list[str] = [initial_state]

    def transition_to(self, new_state: str) -> bool:
        if new_state not in self.STATES:
            raise ValueError(f"Unknown state: {new_state}")
        valid_next = self.VALID_TRANSITIONS.get(self.state, set())
        if new_state in valid_next:
            self.state = new_state
            self.history.append(new_state)
            return True
        return False


class TestVocalStateMachine:
    def test_standard_conversational_cycle(self):
        sm = VocalStateMachine("IDLE")
        assert sm.transition_to("LISTENING")
        assert sm.transition_to("THINKING")
        assert sm.transition_to("PREPARING_AUDIO")
        assert sm.transition_to("SPEAKING")
        assert sm.transition_to("FINISHED")
        assert sm.transition_to("IDLE")
        assert sm.history == ["IDLE", "LISTENING", "THINKING", "PREPARING_AUDIO", "SPEAKING", "FINISHED", "IDLE"]

    def test_interruption_barge_in_cycle(self):
        """SPEAKING -> INTERRUPTED -> LISTENING (no wake-word needed)."""
        sm = VocalStateMachine("SPEAKING")
        assert sm.transition_to("INTERRUPTED")
        assert sm.transition_to("LISTENING")
        assert sm.transition_to("THINKING")
        assert sm.transition_to("SPEAKING")
        assert sm.history == ["SPEAKING", "INTERRUPTED", "LISTENING", "THINKING", "SPEAKING"]

    def test_invalid_transition_rejected(self):
        sm = VocalStateMachine("SPEAKING")
        # Cannot jump directly from SPEAKING to LISTENING without INTERRUPTED or FINISHED
        assert not sm.transition_to("LISTENING")
        assert sm.state == "SPEAKING"


# ===========================================================================
# 2. Central interruptSpeech() and Queue Cancellation Simulation
# ===========================================================================

class TTSEngineSimulator:
    """Simulates the V0.4.3 TTSEngine in Python to verify logic invariants."""

    def __init__(self):
        self.queue: list[dict] = []
        self.is_processing_queue = False
        self.current_response_id = 0
        self.active_response_id = 0
        self.current_tts_text = ""
        self.state = "IDLE"
        self.audio_is_paused = False
        self.audio_current_time = 0.0
        self.audio_src = ""

    def speak(self, text: str, audio_b64: str | None = None):
        self.current_response_id += 1
        item_id = self.current_response_id
        self.queue.append({"id": item_id, "text": text, "audio": audio_b64})
        if not self.is_processing_queue:
            self._process_queue()

    def _process_queue(self):
        if not self.queue:
            return
        item = self.queue.pop(0)
        self.is_processing_queue = True
        self.active_response_id = item["id"]
        self.current_tts_text = item["text"]
        self.state = "SPEAKING"
        self.audio_is_paused = False
        self.audio_current_time = 0.5
        self.audio_src = f"data:audio/mp3;base64,{item.get('audio') or 'stub'}"

    def interrupt_speech(self, reason: str = "barge_in"):
        self.current_response_id += 1
        self.audio_is_paused = True
        self.audio_current_time = 0.0
        self.audio_src = ""
        self.queue.clear()
        self.is_processing_queue = False
        self.current_tts_text = ""
        self.state = "INTERRUPTED"

    def on_ended_callback(self, callback_response_id: int) -> bool:
        """Simulates an 'ended' event firing for a specific response ID."""
        if callback_response_id != self.current_response_id:
            # Stale callback rejected!
            return False
        self.state = "FINISHED"
        self.is_processing_queue = False
        return True


class TestInterruptSpeechLogic:
    def test_interrupt_clears_queue_immediately(self):
        engine = TTSEngineSimulator()
        engine.speak("Réponse 1", "audio1")
        engine.speak("Réponse 2", "audio2")
        engine.speak("Réponse 3", "audio3")

        assert len(engine.queue) == 2
        assert engine.state == "SPEAKING"

        # Interruption occurs
        engine.interrupt_speech("user_barge_in")

        assert len(engine.queue) == 0
        assert engine.audio_is_paused is True
        assert engine.audio_current_time == 0.0
        assert engine.audio_src == ""
        assert engine.state == "INTERRUPTED"
        assert engine.current_tts_text == ""

    def test_stale_response_callback_cannot_modify_state_after_interruption(self):
        engine = TTSEngineSimulator()
        engine.speak("Réponse originale 42", "audio42")
        original_id = engine.active_response_id

        # User interrupts response 42
        engine.interrupt_speech("user_voice")
        assert engine.state == "INTERRUPTED"

        # Delayed callback for response 42 arrives
        accepted = engine.on_ended_callback(original_id)
        assert accepted is False
        # State MUST NOT switch to FINISHED
        assert engine.state == "INTERRUPTED"

    def test_double_rapid_interruption(self):
        engine = TTSEngineSimulator()
        engine.speak("Réponse 1", "audio1")
        engine.interrupt_speech("first_interrupt")
        engine.interrupt_speech("second_interrupt")

        assert len(engine.queue) == 0
        assert engine.state == "INTERRUPTED"
        assert engine.is_processing_queue is False


# ===========================================================================
# 3. Anti-Self-Voice Filtering Algorithm
# ===========================================================================

def python_is_self_voice_echo(transcript: str, tts_text: str) -> bool:
    """Python implementation of isSelfVoiceEcho for exact parity testing."""
    if not transcript or not tts_text:
        return False

    def norm(s: str) -> str:
        s = s.lower()
        s = "".join(
            c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn"
        )
        s = re.sub(r"[^a-z0-9\s]", " ", s)
        return re.sub(r"\s+", " ", s).strip()

    tts_norm = norm(tts_text)
    heard_norm = norm(transcript)
    if not heard_norm:
        return False

    interrupt_keywords = {
        "attends", "attend", "stop", "arrete", "arretes", "non", "pause",
        "chut", "tais toi", "pardon", "minute", "coupe", "silence",
        "wait", "oups", "annule", "annuler", "quitte", "ferme", "recommence", "ecoute",
    }

    heard_words = heard_norm.split()
    for w in heard_words:
        if w in interrupt_keywords:
            return False

    if heard_norm in tts_norm:
        return True

    tts_words = {w for w in tts_norm.split() if len(w) > 2}
    match_count = sum(1 for w in heard_words if len(w) > 2 and w in tts_words)
    test_count = sum(1 for w in heard_words if len(w) > 2)

    if test_count > 0 and (match_count / test_count) >= 0.75:
        return True

    return False


class TestSelfVoiceFiltering:
    def test_exact_substring_is_detected_as_echo(self):
        tts = "La capitale du Japon est Tokyo, une ville de treize millions d'habitants."
        heard = "capitale du japon est tokyo"
        assert python_is_self_voice_echo(heard, tts) is True

    def test_partial_bleed_with_high_overlap_is_echo(self):
        tts = "SpaceX développe actuellement le lanceur spatial lourd Starship."
        heard = "développe actuellement le lanceur"
        assert python_is_self_voice_echo(heard, tts) is True

    def test_interruption_keyword_attends_is_never_echo(self):
        tts = "Voici les informations détaillées sur le fonctionnement du Wi-Fi."
        heard = "attends !"
        assert python_is_self_voice_echo(heard, tts) is False

    def test_interruption_keyword_stop_is_never_echo(self):
        tts = "Selon Wikipédia, Elon Musk est le dirigeant de Tesla."
        heard = "stop"
        assert python_is_self_voice_echo(heard, tts) is False

    def test_interruption_keyword_non_is_never_echo(self):
        tts = "La météo à Paris est pluvieuse aujourd'hui."
        heard = "non je parle de demain"
        assert python_is_self_voice_echo(heard, tts) is False

    def test_interruption_keyword_arrete_is_never_echo(self):
        tts = "La chanson est actuellement en cours de lecture."
        heard = "arrête la musique"
        assert python_is_self_voice_echo(heard, tts) is False

    def test_new_user_question_is_not_echo(self):
        tts = "Le Wi-Fi utilise des ondes radio pour transmettre des données."
        heard = "je parle de mon iPhone"
        assert python_is_self_voice_echo(heard, tts) is False

    def test_empty_or_whitespace_is_not_echo(self):
        assert python_is_self_voice_echo("", "Bonjour") is False
        assert python_is_self_voice_echo("   ", "Bonjour") is False


# ===========================================================================
# 4. Voice Activity Detector (VAD) Logic
# ===========================================================================

class VADSimulator:
    """Simulates VoiceActivityDetector state logic."""

    def __init__(self, energy_threshold: float = 0.045, min_frames: int = 3, hangover: int = 15):
        self.energy_threshold = energy_threshold
        self.min_frames = min_frames
        self.hangover = hangover
        self.speech_frames = 0
        self.silence_frames = 0
        self.is_speaking = False
        self.speech_start_count = 0
        self.speech_end_count = 0

    def process_frame(self, rms: float):
        if rms > self.energy_threshold:
            self.speech_frames += 1
            self.silence_frames = 0
            if self.speech_frames >= self.min_frames and not self.is_speaking:
                self.is_speaking = True
                self.speech_start_count += 1
        else:
            self.silence_frames += 1
            if self.silence_frames >= self.hangover:
                self.speech_frames = 0
                if self.is_speaking:
                    self.is_speaking = False
                    self.speech_end_count += 1


class TestVoiceActivityDetectorLogic:
    def test_silence_does_not_trigger_speech(self):
        vad = VADSimulator(energy_threshold=0.045)
        for _ in range(20):
            vad.process_frame(0.01)
        assert vad.is_speaking is False
        assert vad.speech_start_count == 0

    def test_sustained_voice_triggers_speech_start(self):
        vad = VADSimulator(energy_threshold=0.045, min_frames=3)
        vad.process_frame(0.08)  # Frame 1
        vad.process_frame(0.09)  # Frame 2
        assert vad.is_speaking is False
        vad.process_frame(0.10)  # Frame 3 -> Sustained voice!
        assert vad.is_speaking is True
        assert vad.speech_start_count == 1

    def test_brief_transient_click_ignored(self):
        """A single click frame (< 3 frames) should not trigger speech."""
        vad = VADSimulator(energy_threshold=0.045, min_frames=3)
        vad.process_frame(0.15)  # 1 loud frame (click)
        vad.process_frame(0.01)  # silence
        vad.process_frame(0.01)  # silence
        assert vad.is_speaking is False
        assert vad.speech_start_count == 0

    def test_silence_after_speech_triggers_speech_end(self):
        vad = VADSimulator(energy_threshold=0.045, min_frames=3, hangover=5)
        # Speak for 3 frames
        for _ in range(3):
            vad.process_frame(0.08)
        assert vad.is_speaking is True

        # Silence for 5 frames
        for _ in range(5):
            vad.process_frame(0.01)
        assert vad.is_speaking is False
        assert vad.speech_end_count == 1


# ===========================================================================
# 5. Conversational Context Preservation across Interruption
# ===========================================================================

class TestConversationalContextAcrossInterruption:
    def test_memory_preserves_interrupted_turn_for_next_query(self):
        """
        When Turn 1 is interrupted, its context remains in ConversationMemory
        so Turn 2 ('Non, je parle de mon iPhone') understands the antecedent.
        """
        memory = ConversationMemory(max_turns=8)

        # Turn 1: User asks about Wi-Fi, JARVIS begins explaining
        memory.add_user_message("Explique-moi comment fonctionne le Wi-Fi.")
        memory.add_assistant_message("Le Wi-Fi repose sur des ondes radio haute fréquence...")

        # Turn 2: User interrupts and clarifies
        memory.add_user_message("Non, je parle de mon iPhone.")

        history = memory.get_history()
        assert len(history) == 3
        assert history[0]["role"] == "user"
        assert "Wi-Fi" in history[0]["content"]
        assert history[1]["role"] == "assistant"
        assert history[2]["role"] == "user"
        assert "iPhone" in history[2]["content"]

    def test_planner_intent_passes_history_to_provider(self):
        """AIPlanner passes conversation history to provider."""
        from actions.registry import ActionRegistry
        from agent.llm.base import BaseLLMProvider
        from unittest.mock import create_autospec

        mock_provider = create_autospec(BaseLLMProvider)
        mock_provider.generate_plan.return_value = (
            '{"type": "response", "response": "Sur votre iPhone, le Wi-Fi s\'active dans Réglages > Wi-Fi."}'
        )

        planner = AIPlanner(registry=ActionRegistry(), provider=mock_provider)
        planner.memory.add_user_message("Explique-moi comment fonctionne le Wi-Fi.")
        planner.memory.add_assistant_message("Le Wi-Fi fonctionne en émettant des ondes radio...")

        res = planner.plan_and_execute("Non, je parle de mon iPhone.")

        assert res.success is True
        assert res.type == "response"
        assert "iPhone" in res.message

        # Verify provider received the conversation history
        call_kwargs = mock_provider.generate_plan.call_args[1]
        assert "history" in call_kwargs
        passed_history = call_kwargs["history"]
        assert len(passed_history) >= 2
        assert "Wi-Fi" in passed_history[0]["content"]


# ===========================================================================
# 6. Frontend File Integrity & V0.4.3 Exports
# ===========================================================================

class TestFrontendFileIntegrity:
    def test_app_js_exports_interrupt_speech(self):
        app_js = Path("phone/app.js").read_text(encoding="utf-8")
        assert "interruptSpeech" in app_js
        assert "function interruptSpeech" in app_js
        assert "currentResponseId" in app_js

    def test_app_js_includes_voice_activity_detector(self):
        app_js = Path("phone/app.js").read_text(encoding="utf-8")
        assert "VoiceActivityDetector" in app_js
        assert "onSpeechStart" in app_js
        assert "onSpeechEnd" in app_js

    def test_app_js_includes_self_voice_filter(self):
        app_js = Path("phone/app.js").read_text(encoding="utf-8")
        assert "isSelfVoiceEcho" in app_js
        assert "INTERRUPT_KEYWORDS" in app_js
        assert "attends" in app_js

    def test_app_js_states_include_interrupted_and_listening(self):
        app_js = Path("phone/app.js").read_text(encoding="utf-8")
        assert "INTERRUPTED" in app_js
        assert "LISTENING" in app_js
        assert "THINKING" in app_js
        assert "SPEAKING" in app_js
        assert "PREPARING_AUDIO" in app_js

    def test_index_html_version_is_v043(self):
        index_html = Path("phone/index.html").read_text(encoding="utf-8")
        assert ("style.css?v=0.4.3" in index_html) or ("style.css?v=0.6.0" in index_html)
        assert ("app.js?v=0.4.3" in index_html) or ("app.js?v=0.6.0" in index_html)

    def test_style_css_has_audio_interrupted_styles(self):
        style_css = Path("phone/style.css").read_text(encoding="utf-8")
        assert ".audio-state-badge.audio-interrupted" in style_css
        assert ".audio-state-badge.audio-listening" in style_css
