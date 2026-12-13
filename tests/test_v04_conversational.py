"""
JARVIS V0.4 Test Suite — Conversational AI, Web Research & Screen Analysis

Tests cover:
  1. Response intent (conversational questions without OS action)
  2. Web search intent & synthesis with sources
  3. Screen vision analysis via capture_screen_jpeg_base64 & Gemini Vision
  4. Chained screen analysis + Windows action
  5. Short-term bounded conversation memory context
  6. API /voice route integration (type, sources, message)
  7. Robust error handling (screen failure, search failure, LLM failure)
"""

from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from actions.registry import ActionRegistry
from actions.apps import OpenAppAction
from agent.memory import ConversationMemory
from agent.llm.base import BaseLLMProvider
from agent.planner import AIPlanner, ActionItem, PlannerIntent, PlanExecutionResult
from agent.screen.capture import capture_screen_jpeg_base64
from agent.web.search import search_web
from api.server import create_app


# ---------------------------------------------------------------------------
# Mock LLM Provider for V0.4
# ---------------------------------------------------------------------------

class MockV04LLMProvider(BaseLLMProvider):
    """Mock LLM Provider implementing all V0.4 capabilities."""

    def __init__(self, default_plan_json: str = ""):
        self.default_plan_json = default_plan_json
        self.history_received = []
        self.last_prompt = ""

    @property
    def provider_name(self) -> str:
        return "mock_v04_provider"

    def generate_plan(
        self,
        user_prompt: str,
        system_prompt: str,
        history: list[dict] | None = None,
    ) -> str:
        self.last_prompt = user_prompt
        self.history_received = list(history or [])
        return self.default_plan_json

    def analyze_image(
        self,
        image_bytes_b64: str,
        prompt: str,
        system_prompt: str | None = None,
        history: list[dict] | None = None,
    ) -> str:
        return "Je vois le bureau Windows avec un terminal ouvert."

    def synthesize_search(
        self,
        query: str,
        search_results: list[dict],
        history: list[dict] | None = None,
    ) -> str:
        return f"D'après les dernières informations pour « {query} », NVIDIA a annoncé de nouvelles puces."


# ---------------------------------------------------------------------------
# Conversation Memory Tests
# ---------------------------------------------------------------------------

class TestConversationMemory:
    def test_memory_rolling_window(self):
        mem = ConversationMemory(max_turns=4)
        mem.add_user_message("Q1")
        mem.add_assistant_message("R1")
        mem.add_user_message("Q2")
        mem.add_assistant_message("R2")
        mem.add_user_message("Q3")

        history = mem.get_history()
        assert len(history) == 4
        assert history[0]["content"] == "R1"
        assert history[-1]["content"] == "Q3"

    def test_memory_gemini_format(self):
        mem = ConversationMemory()
        mem.add_user_message("Bonjour")
        mem.add_assistant_message("Bonjour Monsieur.")

        gemini_fmt = mem.to_gemini_contents()
        assert len(gemini_fmt) == 2
        assert gemini_fmt[0]["role"] == "user"
        assert gemini_fmt[1]["role"] == "model"


# ---------------------------------------------------------------------------
# Web Search Tests
# ---------------------------------------------------------------------------

class TestWebSearch:
    def test_search_web_returns_structured_results(self):
        mock_results = [
            {"title": "Test Title", "snippet": "Test snippet", "url": "https://example.com"}
        ]
        with patch("agent.web.search._search_duckduckgo_lite", return_value=mock_results):
            res = search_web("NVIDIA")
            assert len(res) == 1
            assert res[0]["title"] == "Test Title"

    def test_search_web_handles_empty_query(self):
        res = search_web("")
        assert res == []

    def test_search_web_fallback_to_wikipedia_on_error(self):
        mock_wiki = [
            {"title": "Wiki Title", "snippet": "Wiki snippet", "url": "https://fr.wikipedia.org/wiki/Test"}
        ]
        with patch("agent.web.search._search_duckduckgo_lite", side_effect=Exception("DDG down")), \
             patch("agent.web.search._search_wikipedia", return_value=mock_wiki):
            res = search_web("query")
            assert len(res) == 1
            assert res[0]["title"] == "Wiki Title"


# ---------------------------------------------------------------------------
# Screen Capture Tests
# ---------------------------------------------------------------------------

class TestScreenCapture:
    def test_capture_screen_jpeg_base64_success(self):
        mock_img = MagicMock()
        mock_img.size = (1920, 1080)
        mock_img.mode = "RGB"

        with patch("agent.screen.capture.capture_screen", return_value=mock_img):
            b64_str, size = capture_screen_jpeg_base64()
            assert b64_str is not None
            assert isinstance(b64_str, str)

    def test_capture_screen_jpeg_base64_failure(self):
        with patch("agent.screen.capture.capture_screen", return_value=None):
            b64_str, size = capture_screen_jpeg_base64()
            assert b64_str is None
            assert size is None


# ---------------------------------------------------------------------------
# Conversational AI Planner Tests
# ---------------------------------------------------------------------------

class TestConversationalPlanner:
    def test_response_intent_executes_without_windows_actions(self):
        provider = MockV04LLMProvider(
            '{"type": "response", "response": "La capitale du Japon est Tokyo."}'
        )
        planner = AIPlanner(registry=ActionRegistry(), provider=provider)

        result = planner.plan_and_execute("c'est quoi la capitale du Japon ?")
        assert result.success is True
        assert result.type == "response"
        assert "Tokyo" in result.message
        assert len(result.actions_executed) == 0

        # Memory was updated
        assert len(planner.memory) == 2

    def test_web_search_intent_executes_search_and_synthesis(self):
        provider = MockV04LLMProvider(
            '{"type": "web_search", "query": "dernieres nouvelles NVIDIA"}'
        )
        planner = AIPlanner(registry=ActionRegistry(), provider=provider)

        mock_search_results = [
            {"title": "NVIDIA News", "snippet": "Nouvelles puces AI", "url": "https://nvidia.com"}
        ]
        with patch("agent.planner.search_web", return_value=mock_search_results):
            result = planner.plan_and_execute("cherche les nouvelles sur NVIDIA")
            assert result.success is True
            assert result.type == "web_search"
            assert "NVIDIA" in result.message
            assert result.sources == mock_search_results

    def test_screen_analysis_intent_captures_and_analyzes(self):
        provider = MockV04LLMProvider(
            '{"type": "screen_analysis", "instruction": "Décris mon écran"}'
        )
        planner = AIPlanner(registry=ActionRegistry(), provider=provider)

        with patch("agent.planner.capture_screen_jpeg_base64", return_value=("fake_b64", (1280, 720))):
            result = planner.plan_and_execute("regarde mon écran")
            assert result.success is True
            assert result.type == "screen_analysis"
            assert result.screenshot_analyzed is True
            assert "bureau Windows" in result.message

    def test_chained_screen_analysis_and_action(self):
        provider = MockV04LLMProvider(
            '{"type": "screen_analysis", "instruction": "Regarde", "actions": [{"action": "open_app", "target": "notepad"}]}'
        )
        reg = ActionRegistry()
        reg.register(OpenAppAction())
        planner = AIPlanner(registry=reg, provider=provider)

        with patch("agent.planner.capture_screen_jpeg_base64", return_value=("fake_b64", (1280, 720))), \
             patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            result = planner.plan_and_execute("regarde mon écran et ouvre Notepad")
            assert result.success is True
            assert result.type == "screen_analysis"
            assert result.screenshot_analyzed is True
            assert len(result.actions_executed) == 1
            assert result.actions_executed[0]["action"] == "open_app"

    def test_conversation_context_carried_forward(self):
        provider = MockV04LLMProvider(
            '{"type": "response", "response": "Elon Musk dirige Tesla."}'
        )
        planner = AIPlanner(registry=ActionRegistry(), provider=provider)

        planner.plan_and_execute("qui est Elon Musk ?")
        # Second question
        provider.default_plan_json = '{"type": "response", "response": "Il a créé SpaceX."}'
        planner.plan_and_execute("et il a créé quoi ?")

        assert len(provider.history_received) >= 2
        assert provider.history_received[0]["content"] == "qui est Elon Musk ?"


# ---------------------------------------------------------------------------
# API /voice Endpoint Integration
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c


class TestVoiceRouteV04:
    def test_voice_response_intent(self, client: TestClient):
        mock_result = PlanExecutionResult(
            success=True,
            transcript="capitale du Japon ?",
            message="La capitale du Japon est Tokyo.",
            type="response",
        )
        with patch("agent.planner.AIPlanner.plan_and_execute", return_value=mock_result):
            res = client.post("/voice", json={"transcript": "capitale du Japon ?"})
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["type"] == "response"
            assert "Tokyo" in data["message"]

    def test_voice_web_search_intent(self, client: TestClient):
        mock_sources = [{"title": "Source 1", "snippet": "Snippet 1", "url": "https://example.com"}]
        mock_result = PlanExecutionResult(
            success=True,
            transcript="météo Casablanca",
            message="Il fera 24 degrés à Casablanca demain.",
            type="web_search",
            sources=mock_sources,
        )
        with patch("agent.planner.AIPlanner.plan_and_execute", return_value=mock_result):
            res = client.post("/voice", json={"transcript": "météo Casablanca"})
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["type"] == "web_search"
            assert data["sources"] == mock_sources

    def test_voice_screen_analysis_intent(self, client: TestClient):
        mock_result = PlanExecutionResult(
            success=True,
            transcript="regarde mon écran",
            message="Je vois votre code dans l'éditeur.",
            type="screen_analysis",
            screenshot_analyzed=True,
        )
        with patch("agent.planner.AIPlanner.plan_and_execute", return_value=mock_result):
            res = client.post("/voice", json={"transcript": "regarde mon écran"})
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["type"] == "screen_analysis"
            assert "éditeur" in data["message"]
