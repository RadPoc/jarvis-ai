"""
JARVIS — AI Planner & V0.3 Actions Test Suite

Comprehensive tests for:
  - ActionItem and ActionPlan Pydantic validation
  - Security constraints (shell rejection, unapproved action rejection, unsafe URL rejection)
  - LLM provider abstraction and structured planning
  - Deterministic fallback when LLM fails or is unconfigured
  - Sequential execution engine & halting on failure
  - Media, Spotify, Volume, and Browser action execution
"""

import json
from unittest.mock import MagicMock, patch
import pytest
from pydantic import ValidationError

from actions.apps import OpenAppAction
from actions.browser import BrowserOpenAction, BrowserSearchAction, YouTubeSearchAction
from actions.media import (
    MediaControlAction,
    SpotifyPlayAction,
    SpotifySearchAction,
    VolumeAction,
    VK_MEDIA_PLAY_PAUSE,
    VK_MEDIA_NEXT_TRACK,
    VK_MEDIA_PREV_TRACK,
)
from actions.registry import ActionRegistry
from agent.llm.base import BaseLLMProvider
from agent.planner import AIPlanner, ActionItem, ActionPlan, ALLOWED_ACTIONS


class DummyLLMProvider(BaseLLMProvider):
    """Mock LLM provider returning predetermined JSON responses."""

    def __init__(self, response_text: str = ""):
        self.response_text = response_text
        self.last_prompt = ""

    @property
    def provider_name(self) -> str:
        return "mock_provider"

    def generate_plan(self, user_prompt: str, system_prompt: str) -> str:
        self.last_prompt = user_prompt
        if isinstance(self.response_text, Exception):
            raise self.response_text
        return self.response_text


@pytest.fixture()
def full_registry() -> ActionRegistry:
    """Registry populated with all 12 V0.3 actions."""
    reg = ActionRegistry()
    reg.register(OpenAppAction())
    reg.register(SpotifySearchAction())
    reg.register(SpotifyPlayAction())
    reg.register(MediaControlAction("media_play_pause", VK_MEDIA_PLAY_PAUSE, "Lecture/Pause."))
    reg.register(MediaControlAction("media_next", VK_MEDIA_NEXT_TRACK, "Piste suivante."))
    reg.register(MediaControlAction("media_previous", VK_MEDIA_PREV_TRACK, "Piste précédente."))
    reg.register(VolumeAction("volume_set"))
    reg.register(VolumeAction("volume_up"))
    reg.register(VolumeAction("volume_down"))
    reg.register(BrowserOpenAction())
    reg.register(BrowserSearchAction())
    reg.register(YouTubeSearchAction())
    return reg


# ===========================================================================
# 1. Pydantic Schema Validation & Security Tests
# ===========================================================================


class TestActionPlanValidation:
    def test_valid_open_app(self):
        item = ActionItem(action="open_app", target="spotify")
        assert item.action == "open_app"
        assert item.target == "spotify"

    def test_unknown_action_rejected(self):
        with pytest.raises(ValidationError):
            ActionItem(action="run_shell", target="cmd")

    def test_open_app_invalid_target_rejected(self):
        with pytest.raises(ValidationError):
            ActionItem(action="open_app", target="malware.exe")

    def test_shell_command_in_action_name_rejected(self):
        with pytest.raises(ValidationError):
            ActionItem(action="powershell -Command evil")

    def test_browser_open_safe_url(self):
        item = ActionItem(action="browser_open", url="https://www.google.com")
        assert item.url == "https://www.google.com"

    def test_browser_open_unsafe_url_rejected(self):
        for unsafe in [
            "file:///C:/Windows/System32/cmd.exe",
            "javascript:alert(1)",
            "data:text/html,<script>evil</script>",
            "https://google.com; rm -rf /",
            "ftp://files.com",
            "",
        ]:
            with pytest.raises(ValidationError):
                ActionItem(action="browser_open", url=unsafe)

    def test_volume_set_limits(self):
        valid = ActionItem(action="volume_set", level=50)
        assert valid.level == 50

        with pytest.raises(ValidationError):
            ActionItem(action="volume_set", level=150)

        with pytest.raises(ValidationError):
            ActionItem(action="volume_set", level=-5)

    def test_spotify_play_requires_song(self):
        item = ActionItem(action="spotify_play", song="Without Me", artist="Eminem")
        assert item.song == "Without Me"
        assert item.artist == "Eminem"

        with pytest.raises(ValidationError):
            ActionItem(action="spotify_play", song="")

    def test_action_plan_requires_at_least_one_action(self):
        with pytest.raises(ValidationError):
            ActionPlan(actions=[])


# ===========================================================================
# 2. AI Planner with Mocked LLM & Fallback Tests
# ===========================================================================


class TestAIPlanner:
    def test_plan_single_action_spotify(self, full_registry):
        llm_response = json.dumps({
            "actions": [{"action": "open_app", "target": "spotify"}]
        })
        provider = DummyLLMProvider(llm_response)
        planner = AIPlanner(registry=full_registry, provider=provider)

        plan, fallback_used = planner.plan("ouvre Spotify")
        assert fallback_used is False
        assert plan is not None
        assert len(plan.actions) == 1
        assert plan.actions[0].action == "open_app"
        assert plan.actions[0].target == "spotify"

    def test_plan_multi_action_spotify_and_play(self, full_registry):
        llm_response = json.dumps({
            "actions": [
                {"action": "open_app", "target": "spotify"},
                {"action": "spotify_play", "song": "Without Me", "artist": "Eminem"}
            ]
        })
        provider = DummyLLMProvider(llm_response)
        planner = AIPlanner(registry=full_registry, provider=provider)

        plan, fallback_used = planner.plan("ouvre Spotify et joue Without Me d'Eminem")
        assert fallback_used is False
        assert plan is not None
        assert len(plan.actions) == 2
        assert plan.actions[0].action == "open_app"
        assert plan.actions[1].action == "spotify_play"
        assert plan.actions[1].song == "Without Me"
        assert plan.actions[1].artist == "Eminem"

    def test_plan_youtube_search(self, full_registry):
        llm_response = json.dumps({
            "actions": [{"action": "youtube_search", "query": "la nouvelle vidéo de Mastu"}]
        })
        provider = DummyLLMProvider(llm_response)
        planner = AIPlanner(registry=full_registry, provider=provider)

        plan, fallback_used = planner.plan("cherche la nouvelle vidéo de Mastu sur YouTube")
        assert plan is not None
        assert plan.actions[0].action == "youtube_search"
        assert plan.actions[0].query == "la nouvelle vidéo de Mastu"

    def test_plan_volume_controls(self, full_registry):
        provider = DummyLLMProvider(json.dumps({"actions": [{"action": "volume_up", "step": 5}]}))
        planner = AIPlanner(registry=full_registry, provider=provider)
        plan, _ = planner.plan("monte le volume")
        assert plan.actions[0].action == "volume_up"
        assert plan.actions[0].step == 5

        provider.response_text = json.dumps({"actions": [{"action": "volume_down", "step": 10}]})
        plan, _ = planner.plan("baisse le volume")
        assert plan.actions[0].action == "volume_down"
        assert plan.actions[0].step == 10

        provider.response_text = json.dumps({"actions": [{"action": "volume_set", "level": 50}]})
        plan, _ = planner.plan("mets le volume à 50")
        assert plan.actions[0].action == "volume_set"
        assert plan.actions[0].level == 50

    def test_plan_media_controls(self, full_registry):
        provider = DummyLLMProvider(json.dumps({"actions": [{"action": "media_play_pause"}]}))
        planner = AIPlanner(registry=full_registry, provider=provider)
        plan, _ = planner.plan("pause")
        assert plan.actions[0].action == "media_play_pause"

    def test_fallback_when_llm_fails_with_network_error(self, full_registry):
        provider = DummyLLMProvider(RuntimeError("Connection timeout"))
        planner = AIPlanner(registry=full_registry, provider=provider)

        # "ouvre Notepad" is supported by deterministic mapper
        plan, fallback_used = planner.plan("ouvre Notepad")
        assert fallback_used is True
        assert plan is not None
        assert plan.actions[0].action == "open_app"
        assert plan.actions[0].target == "notepad"

    def test_fallback_when_llm_returns_malformed_json(self, full_registry):
        provider = DummyLLMProvider("Sorry, I cannot help with that.")
        planner = AIPlanner(registry=full_registry, provider=provider)

        plan, fallback_used = planner.plan("ouvre Spotify")
        assert fallback_used is True
        assert plan is not None
        assert plan.actions[0].target == "spotify"

    def test_fallback_when_llm_returns_disallowed_action(self, full_registry):
        provider = DummyLLMProvider(json.dumps({"actions": [{"action": "delete_hard_drive"}]}))
        planner = AIPlanner(registry=full_registry, provider=provider)

        # Disallowed action fails validation -> falls back to deterministic mapper
        plan, fallback_used = planner.plan("ouvre Notepad")
        assert fallback_used is True
        assert plan is not None
        assert plan.actions[0].target == "notepad"

    def test_fallback_when_no_llm_provider(self, full_registry):
        planner = AIPlanner(registry=full_registry, provider=None)
        plan, fallback_used = planner.plan("ouvre la calculatrice")
        assert fallback_used is True
        assert plan is not None
        assert plan.actions[0].target == "calculator"


# ===========================================================================
# 3. Execution Pipeline Tests
# ===========================================================================


class TestExecutionPipeline:
    def test_execute_multi_action_success(self, full_registry):
        plan = ActionPlan(actions=[
            ActionItem(action="open_app", target="notepad"),
            ActionItem(action="volume_up", step=5),
        ])
        planner = AIPlanner(registry=full_registry, provider=None)

        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True), \
             patch("actions.media._send_virtual_key", return_value=True):
            result = planner.execute_plan(plan, "ouvre Notepad et monte le volume")

        assert result.success is True
        assert len(result.actions_executed) == 2
        assert result.first_action == "open_app"
        assert result.first_target == "notepad"

    def test_execute_halts_when_first_action_fails(self, full_registry):
        plan = ActionPlan(actions=[
            ActionItem(action="open_app", target="spotify"),
            ActionItem(action="spotify_play", song="Without Me", artist="Eminem"),
        ])
        planner = AIPlanner(registry=full_registry, provider=None)

        # Simulate open_app failure (e.g. process not running / exe missing)
        with patch("actions.apps.Path.exists", return_value=False), \
             patch("actions.media.os.startfile") as mock_spotify_play:
            result = planner.execute_plan(plan, "ouvre Spotify et joue Without Me")

        assert result.success is False
        # Crucial: spotify_play was NEVER executed because step 1 failed
        assert len(result.actions_executed) == 1
        assert result.actions_executed[0]["action"] == "open_app"
        mock_spotify_play.assert_not_called()


# ===========================================================================
# 4. LLM Provider Factory & Gemini Provider Tests
# ===========================================================================


class TestLLMProviders:
    def test_gemini_provider_formats_payload_and_extracts_json(self):
        from agent.llm.provider import GeminiProvider

        provider = GeminiProvider(api_key="AIzaSyDummyKey123", model="gemini-2.0-flash")
        assert "gemini" in provider.provider_name

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": '{"actions": [{"action": "open_app", "target": "spotify"}]}'}
                        ]
                    }
                }
            ]
        }
        mock_resp.raise_for_status = MagicMock()

        with patch("httpx.Client.post", return_value=mock_resp) as mock_post:
            result = provider.generate_plan("ouvre spotify", "system instructions")

        assert result == '{"actions": [{"action": "open_app", "target": "spotify"}]}'
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args[1]
        assert "application/json" in call_kwargs["json"]["generationConfig"]["responseMimeType"]

    def test_factory_auto_detects_gemini_from_key(self):
        from agent.llm.provider import get_llm_provider, GeminiProvider

        with patch("agent.llm.provider.JARVIS_LLM_API_KEY", "AIzaSyFakeKey"), \
             patch("agent.llm.provider.JARVIS_LLM_BASE_URL", ""), \
             patch("agent.llm.provider.JARVIS_LLM_MODEL", ""):
            prov = get_llm_provider()
            assert isinstance(prov, GeminiProvider)
            assert prov.model == "gemini-3.6-flash"

    def test_factory_auto_detects_groq_from_key(self):
        from agent.llm.provider import get_llm_provider, OpenAICompatibleProvider

        with patch("agent.llm.provider.JARVIS_LLM_API_KEY", "gsk_FakeGroqKey"), \
             patch("agent.llm.provider.JARVIS_LLM_BASE_URL", ""), \
             patch("agent.llm.provider.JARVIS_LLM_MODEL", ""):
            prov = get_llm_provider()
            assert isinstance(prov, OpenAICompatibleProvider)
            assert "groq.com" in prov.base_url
