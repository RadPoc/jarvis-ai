"""
JARVIS — Voice & Intent Tests (V0.2)

Covers:
  1. Intent mapper — French & English, wake-word stripping, edge cases
  2. POST /voice endpoint — happy path, no-match, pipeline integration
  3. CORS headers — allowed and disallowed origins
  4. V0.1 regression — existing shell-command rejection still works
"""

from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from config.settings import VERSION
from intent.mapper import MappedIntent, map_intent, strip_wake_word


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def client():
    with patch("agent.llm.provider.JARVIS_LLM_API_KEY", ""):
        app = create_app()
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


# ---------------------------------------------------------------------------
# Intent mapper tests
# ---------------------------------------------------------------------------

class TestStripWakeWord:
    def test_strips_jarvis_prefix(self):
        assert strip_wake_word("Jarvis, ouvre Spotify") == "ouvre Spotify"

    def test_strips_hey_jarvis(self):
        assert strip_wake_word("hey jarvis, open Chrome") == "open Chrome"

    def test_no_wake_word_unchanged(self):
        assert strip_wake_word("open Spotify") == "open Spotify"

    def test_case_insensitive(self):
        assert strip_wake_word("JARVIS ouvre notepad") == "ouvre notepad"


class TestMapIntentFrench:
    def test_ouvre_spotify(self):
        result = map_intent("Jarvis, ouvre Spotify")
        assert result == MappedIntent(action="open_app", target="spotify")

    def test_ouvre_chrome(self):
        result = map_intent("Jarvis, ouvre Chrome")
        assert result == MappedIntent(action="open_app", target="chrome")

    def test_ouvre_notepad(self):
        result = map_intent("Jarvis, ouvre Notepad")
        assert result == MappedIntent(action="open_app", target="notepad")

    def test_bloc_notes(self):
        result = map_intent("ouvre le bloc-notes")
        assert result == MappedIntent(action="open_app", target="notepad")

    def test_calculatrice(self):
        result = map_intent("lance la calculatrice")
        assert result == MappedIntent(action="open_app", target="calculator")

    def test_navigateur(self):
        result = map_intent("ouvre le navigateur")
        assert result == MappedIntent(action="open_app", target="chrome")


class TestMapIntentEnglish:
    def test_open_spotify(self):
        result = map_intent("Jarvis, open Spotify")
        assert result == MappedIntent(action="open_app", target="spotify")

    def test_open_chrome(self):
        result = map_intent("open Chrome")
        assert result == MappedIntent(action="open_app", target="chrome")

    def test_open_notepad(self):
        result = map_intent("open Notepad")
        assert result == MappedIntent(action="open_app", target="notepad")

    def test_open_calculator(self):
        result = map_intent("hey Jarvis, open Calculator")
        assert result == MappedIntent(action="open_app", target="calculator")

    def test_start_spotify(self):
        result = map_intent("start Spotify")
        assert result == MappedIntent(action="open_app", target="spotify")

    def test_launch_chrome(self):
        result = map_intent("launch Chrome please")
        assert result == MappedIntent(action="open_app", target="chrome")


class TestMapIntentEdgeCases:
    def test_no_match_returns_none(self):
        assert map_intent("play some music") is None

    def test_empty_string_returns_none(self):
        assert map_intent("") is None

    def test_whitespace_returns_none(self):
        assert map_intent("   ") is None

    def test_garbage_returns_none(self):
        assert map_intent("xkcd foobar baz") is None

    def test_shell_injection_returns_none(self):
        """Verify that shell strings produce no match — not arbitrary execution."""
        assert map_intent("rm -rf /") is None
        assert map_intent("shutdown now") is None
        assert map_intent("powershell -Command evil") is None

    def test_case_insensitive_matching(self):
        result = map_intent("JARVIS OPEN SPOTIFY")
        assert result is not None
        assert result.target == "spotify"


# ---------------------------------------------------------------------------
# POST /voice endpoint tests
# ---------------------------------------------------------------------------

class TestVoiceEndpoint:
    def test_voice_spotify_french(self, client):
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            response = client.post("/voice", json={"transcript": "Jarvis, ouvre Spotify"})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["mapped_action"] == "open_app"
        assert data["mapped_target"] == "spotify"
        assert data["transcript"] == "Jarvis, ouvre Spotify"

    def test_voice_chrome_english(self, client):
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            response = client.post("/voice", json={"transcript": "open Chrome"})

        assert response.status_code == 200
        assert response.json()["success"] is True
        assert response.json()["mapped_target"] == "chrome"

    def test_voice_no_match_returns_200_with_false_success(self, client):
        """Unrecognised commands return 200 (not an error), success=False."""
        response = client.post("/voice", json={"transcript": "play some music"})
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert data["error"] == "no_intent_match"
        assert data["mapped_action"] is None
        assert data["mapped_target"] is None

    def test_voice_shell_injection_rejected(self, client):
        """Shell-like transcripts must never execute anything."""
        response = client.post("/voice", json={"transcript": "rm -rf /"})
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert data["mapped_action"] is None

    def test_voice_missing_field_returns_422(self, client):
        response = client.post("/voice", json={})
        assert response.status_code == 422

    def test_voice_empty_transcript(self, client):
        response = client.post("/voice", json={"transcript": "   "})
        assert response.status_code == 200
        assert response.json()["success"] is False

    def test_voice_notepad_with_exe_not_found(self, client):
        """If the exe is missing, /voice returns HTTP 200 with success=False.
        The command WAS recognized — the failure is at the OS level, not the intent level."""
        with patch("actions.apps.Path.exists", return_value=False):
            response = client.post("/voice", json={"transcript": "open Notepad"})
        # Always 200 — the request was valid; success=False signals the failure
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        # Intent WAS matched — these fields must be populated
        assert data["mapped_action"] == "open_app"
        assert data["mapped_target"] == "notepad"
        # Error must not be no_intent_match (that would mean wrong UI message)
        assert data["error"] != "no_intent_match"

    # ---- Tests for each exact command the user reported as failing ----------

    def test_ouvre_spotify_french(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "ouvre Spotify"})
        assert r.status_code == 200
        d = r.json()
        assert d["mapped_action"] == "open_app"
        assert d["mapped_target"] == "spotify"
        assert d["success"] is True

    def test_lance_spotify_french(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "lance Spotify"})
        assert r.status_code == 200
        assert r.json()["mapped_target"] == "spotify"
        assert r.json()["success"] is True

    def test_open_spotify_english(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "open Spotify"})
        assert r.status_code == 200
        assert r.json()["mapped_target"] == "spotify"
        assert r.json()["success"] is True

    def test_ouvre_chrome_french(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "ouvre Chrome"})
        assert r.status_code == 200
        assert r.json()["mapped_target"] == "chrome"
        assert r.json()["success"] is True

    def test_ouvre_notepad_french(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "ouvre Notepad"})
        assert r.status_code == 200
        assert r.json()["mapped_target"] == "notepad"
        assert r.json()["success"] is True

    def test_ouvre_calculatrice_french(self, client):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            r = client.post("/voice", json={"transcript": "ouvre la calculatrice"})
        assert r.status_code == 200
        assert r.json()["mapped_target"] == "calculator"
        assert r.json()["success"] is True

    def test_recognized_but_exe_missing_shows_correct_error(self, client):
        """When intent is recognized but exe path is wrong, error must NOT be no_intent_match."""
        with patch("actions.apps.Path.exists", return_value=False):
            r = client.post("/voice", json={"transcript": "ouvre Spotify"})
        assert r.status_code == 200
        d = r.json()
        assert d["success"] is False
        assert d["mapped_action"] == "open_app"
        assert d["mapped_target"] == "spotify"
        # This is the critical check: NOT a "not recognized" error
        assert d["error"] != "no_intent_match", \
            "UI bug: would show 'Commande non reconnue' for a recognized command"


# ---------------------------------------------------------------------------
# CORS tests
# ---------------------------------------------------------------------------

class TestCORS:
    def test_allowed_origin_gets_cors_header(self, client):
        response = client.get(
            "/health",
            headers={"Origin": "http://localhost:8000"},
        )
        assert response.status_code == 200
        assert "access-control-allow-origin" in response.headers

    def test_unknown_origin_has_no_allow_header(self, client):
        response = client.get(
            "/health",
            headers={"Origin": "https://evil.example.com"},
        )
        # FastAPI returns 200 but without the ACAO header for disallowed origins
        assert "access-control-allow-origin" not in response.headers

    def test_preflight_allowed_origin(self, client):
        response = client.options(
            "/command",
            headers={
                "Origin": "http://localhost:8000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert response.status_code == 200
        assert "access-control-allow-origin" in response.headers


# ---------------------------------------------------------------------------
# V0.1 regression tests — ensure nothing is broken
# ---------------------------------------------------------------------------

class TestV01Regression:
    def test_health_still_works(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert r.json()["version"] == VERSION

    def test_command_endpoint_still_works(self, client):
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            r = client.post("/command", json={"action": "open_app", "target": "notepad"})
        assert r.status_code == 200
        assert r.json()["success"] is True

    def test_shell_command_still_rejected(self, client):
        r = client.post("/command", json={"action": "run_shell", "target": "cmd"})
        assert r.status_code == 400
        assert r.json()["success"] is False

    def test_arbitrary_target_still_rejected(self, client):
        r = client.post("/command", json={"action": "open_app", "target": "malware.exe"})
        assert r.status_code == 400
        assert r.json()["success"] is False

    def test_edge_is_registered_target(self, client):
        """Edge was added to allowlist in V0.2.1 — verify it's registered."""
        r = client.get("/status")
        assert r.status_code == 200
        targets = r.json()["registered_targets"]
        assert "notepad" in targets
        assert "spotify" in targets
        assert "edge" in targets

