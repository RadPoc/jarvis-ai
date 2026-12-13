"""
JARVIS V0.4.2 — TTS & Audio Tests

Covers:
  - clean_text_for_speech: URL removal, Markdown, emojis, bullet lists,
    numbered lists, HTML tags, JSON-like content, edge cases
  - _trim_to_sentence: sentence-boundary trimming
  - synthesize_speech_base64: success, failure, empty input, rate/pitch params
  - Voice params: default values verified
"""

from __future__ import annotations

import asyncio
import base64
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ── Helpers ────────────────────────────────────────────────────────────────────

from agent.tts import (
    DEFAULT_PITCH,
    DEFAULT_RATE,
    DEFAULT_VOICE,
    MAX_SPEECH_CHARS,
    _trim_to_sentence,
    clean_text_for_speech,
    synthesize_speech_base64,
)


# ===========================================================================
# clean_text_for_speech
# ===========================================================================

class TestCleanTextForSpeech:
    def test_empty_input_returns_empty(self):
        assert clean_text_for_speech("") == ""

    def test_none_like_falsy_handled(self):
        # The function signature takes str, but ensure "" path is covered
        assert clean_text_for_speech("") == ""

    def test_removes_raw_url(self):
        text = "Voici le lien: https://www.google.com/search?q=test pour plus d'infos."
        result = clean_text_for_speech(text)
        assert "https" not in result
        assert "google" not in result
        assert "Voici le lien" in result

    def test_preserves_markdown_link_title(self):
        text = "Consultez [Google](https://google.com) pour plus d'informations."
        result = clean_text_for_speech(text)
        assert "Google" in result
        assert "https" not in result

    def test_removes_bold_markdown(self):
        text = "JARVIS est **très puissant** et **rapide**."
        result = clean_text_for_speech(text)
        assert "**" not in result
        assert "très puissant" in result
        assert "rapide" in result

    def test_removes_italic_markdown(self):
        text = "C'est _incroyable_ et *fantastique*."
        result = clean_text_for_speech(text)
        assert "_" not in result
        assert "*" not in result
        assert "incroyable" in result

    def test_removes_heading_markers(self):
        text = "## Section principale\n### Sous-section\nContenu ici."
        result = clean_text_for_speech(text)
        assert "#" not in result
        assert "Section principale" in result
        assert "Contenu ici" in result

    def test_converts_bullet_list_to_sentences(self):
        text = "Points importants:\n- Premier point\n- Deuxième point\n- Troisième point"
        result = clean_text_for_speech(text)
        assert "-" not in result
        assert "Premier point" in result
        assert "Deuxième point" in result
        assert "Troisième point" in result

    def test_converts_numbered_list_to_sentences(self):
        text = "Étapes:\n1. Ouvrir l'application\n2. Se connecter\n3. Naviguer"
        result = clean_text_for_speech(text)
        # Numbers should not appear in "1. " form
        assert "1." not in result
        assert "Ouvrir" in result
        assert "connecter" in result

    def test_removes_emojis(self):
        text = "Bonjour 👋 ! Je suis JARVIS 🤖 votre assistant 🎯."
        result = clean_text_for_speech(text)
        assert "👋" not in result
        assert "🤖" not in result
        assert "🎯" not in result
        assert "Bonjour" in result
        assert "JARVIS" in result

    def test_removes_html_tags(self):
        text = "La réponse est <strong>Paris</strong> et <br> c'est correct."
        result = clean_text_for_speech(text)
        assert "<strong>" not in result
        assert "<br>" not in result
        assert "Paris" in result

    def test_removes_inline_code(self):
        text = "Utilisez la commande `pip install edge-tts` pour installer."
        result = clean_text_for_speech(text)
        assert "`" not in result
        assert "pip install" not in result
        assert "installer" in result

    def test_removes_code_fence(self):
        text = "Voici un exemple:\n```python\nprint('hello')\n```\nFin."
        result = clean_text_for_speech(text)
        assert "```" not in result
        assert "print" not in result
        assert "Fin" in result

    def test_collapses_multiple_newlines(self):
        text = "Première phrase.\n\n\nDeuxième phrase.\n\n\n\nTroisième phrase."
        result = clean_text_for_speech(text)
        assert "\n\n" not in result
        assert "Première phrase" in result
        assert "Deuxième phrase" in result

    def test_normalises_excessive_whitespace(self):
        text = "Mot1    Mot2       Mot3"
        result = clean_text_for_speech(text)
        assert "  " not in result
        assert "Mot1 Mot2 Mot3" == result

    def test_removes_tilde_and_caret(self):
        text = "C'est ~incroyable~ et ^parfait^."
        result = clean_text_for_speech(text)
        assert "~" not in result
        assert "^" not in result

    def test_handles_already_clean_text(self):
        text = "Bonjour, je suis JARVIS. La capitale du Japon est Tokyo."
        result = clean_text_for_speech(text)
        assert result == text

    def test_strips_leading_dot_from_list_artifact(self):
        text = "- Seul élément"
        result = clean_text_for_speech(text)
        # Should not start with a dot
        assert not result.startswith(".")

    def test_complex_mixed_content(self):
        """Real-world Gemini response with mixed formatting."""
        text = (
            "## Résultat de recherche 🌐\n\n"
            "**Elon Musk** est un entrepreneur américain né en 1971.\n\n"
            "- Il dirige [Tesla](https://tesla.com) et SpaceX.\n"
            "- Il possède également X (anciennement Twitter).\n\n"
            "Sources : https://fr.wikipedia.org/wiki/Elon_Musk"
        )
        result = clean_text_for_speech(text)
        assert "##" not in result
        assert "**" not in result
        assert "https" not in result
        assert "🌐" not in result
        assert "Elon Musk" in result
        assert "Tesla" in result  # Link title preserved
        assert "SpaceX" in result


# ===========================================================================
# _trim_to_sentence
# ===========================================================================

class TestTrimToSentence:
    def test_short_text_unchanged(self):
        text = "Bonjour. Comment puis-je vous aider ?"
        assert _trim_to_sentence(text, 200) == text

    def test_trims_at_sentence_boundary(self):
        text = "Première phrase complète. Deuxième phrase longue qui dépasse. Troisième."
        result = _trim_to_sentence(text, 30)
        # Should end at a period
        assert result.endswith(".")
        assert len(result) <= 30

    def test_fallback_ellipsis_when_no_boundary(self):
        text = "UnSeulMotSansEspaceNiPonctuation" * 5
        result = _trim_to_sentence(text, 20)
        assert result.endswith("…")

    def test_exactly_at_limit_unchanged(self):
        text = "Texte exact."
        assert _trim_to_sentence(text, len(text)) == text

    def test_trims_exclamation(self):
        text = "Quelle bonne nouvelle! Et voici la suite qui est très longue."
        result = _trim_to_sentence(text, 25)
        assert result.endswith("!")

    def test_trims_question_mark(self):
        text = "Où est Paris? C'est une longue question qui continue indéfiniment."
        result = _trim_to_sentence(text, 15)
        assert result.endswith("?")


# ===========================================================================
# synthesize_speech_base64
# ===========================================================================

class TestSynthesizeSpeechBase64:
    def _make_fake_stream(self, audio_data: bytes):
        """Build an async generator that yields one audio chunk."""
        async def _stream():
            yield {"type": "audio", "data": audio_data}
            yield {"type": "WordBoundary", "text": "some"}  # non-audio, should be ignored
        return _stream()

    @pytest.mark.asyncio
    async def test_returns_base64_on_success(self):
        fake_audio = b"\xff\xfb\x90\x00" * 100  # fake MP3 bytes
        expected_b64 = base64.b64encode(fake_audio).decode("ascii")

        mock_communicate = MagicMock()
        mock_communicate.stream = MagicMock(return_value=self._make_fake_stream(fake_audio))

        with patch("edge_tts.Communicate", return_value=mock_communicate):
            result = await synthesize_speech_base64("Bonjour le monde.")

        assert result == expected_b64

    @pytest.mark.asyncio
    async def test_returns_none_on_empty_text(self):
        result = await synthesize_speech_base64("")
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_single_char(self):
        result = await synthesize_speech_base64(".")
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_only_whitespace(self):
        result = await synthesize_speech_base64("   ")
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_when_no_audio_chunks(self):
        async def _empty_stream():
            yield {"type": "WordBoundary", "text": "test"}  # no audio chunk

        mock_communicate = MagicMock()
        mock_communicate.stream = MagicMock(return_value=_empty_stream())

        with patch("edge_tts.Communicate", return_value=mock_communicate):
            result = await synthesize_speech_base64("Test text.")

        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_exception(self):
        with patch("edge_tts.Communicate", side_effect=Exception("Network error")):
            result = await synthesize_speech_base64("Bonjour.")
        assert result is None

    @pytest.mark.asyncio
    async def test_passes_voice_rate_pitch_to_communicate(self):
        fake_audio = b"\xff" * 50
        mock_communicate = MagicMock()
        mock_communicate.stream = MagicMock(return_value=self._make_fake_stream(fake_audio))

        with patch("edge_tts.Communicate", return_value=mock_communicate) as mock_cls:
            await synthesize_speech_base64(
                "Test.", voice="fr-FR-DeniseNeural", rate="-5%", pitch="-3Hz"
            )
            mock_cls.assert_called_once_with(
                "Test.", voice="fr-FR-DeniseNeural", rate="-5%", pitch="-3Hz"
            )

    @pytest.mark.asyncio
    async def test_uses_default_voice_rate_pitch(self):
        """Default params must match V0.4.2 values."""
        fake_audio = b"\xff" * 50
        mock_communicate = MagicMock()
        mock_communicate.stream = MagicMock(return_value=self._make_fake_stream(fake_audio))

        with patch("edge_tts.Communicate", return_value=mock_communicate) as mock_cls:
            await synthesize_speech_base64("Test défaut.")
            mock_cls.assert_called_once_with(
                "Test défaut.",
                voice=DEFAULT_VOICE,
                rate=DEFAULT_RATE,
                pitch=DEFAULT_PITCH,
            )

    @pytest.mark.asyncio
    async def test_text_is_cleaned_before_synthesis(self):
        """Markdown and URLs must be stripped before passing to edge_tts."""
        raw_text = "**Important**: voir https://example.com pour les détails."
        fake_audio = b"\xaa" * 50
        mock_communicate = MagicMock()
        mock_communicate.stream = MagicMock(return_value=self._make_fake_stream(fake_audio))

        with patch("edge_tts.Communicate", return_value=mock_communicate) as mock_cls:
            await synthesize_speech_base64(raw_text)
            called_text = mock_cls.call_args[0][0]
            assert "**" not in called_text
            assert "https" not in called_text
            assert "Important" in called_text


# ===========================================================================
# Default constants
# ===========================================================================

class TestDefaultConstants:
    def test_default_voice_is_henri_neural(self):
        assert DEFAULT_VOICE == "fr-FR-HenriNeural"

    def test_default_rate_is_minus_8_percent(self):
        assert DEFAULT_RATE == "-8%"

    def test_default_pitch_is_minus_2hz(self):
        assert DEFAULT_PITCH == "-2Hz"

    def test_max_chars_is_reasonable(self):
        assert 500 <= MAX_SPEECH_CHARS <= 800
