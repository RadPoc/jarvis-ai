"""
JARVIS — V0.6.0 Remote Access Hardening, Workflows & Observability Tests

Covers:
  1. API Security & Bearer Token Authentication (Local exemption vs Remote enforcement)
  2. Sliding-Window Rate Limiter (60 req/min/IP with 429 and Retry-After)
  3. Enriched System Observability in GET /status (Zero secret leakage)
  4. Quick Commands & Deterministic Workflows Engine (GET /api/quick-commands, POST execute)
"""

from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from api.security import (
    SlidingWindowRateLimiter,
    extract_token,
    is_local_request,
    rate_limiter,
)
from api.server import create_app
from config.settings import VERSION


@pytest.fixture()
def client():
    with patch("agent.llm.provider.JARVIS_LLM_API_KEY", ""):
        app = create_app()
        rate_limiter.reset()
        with TestClient(app, raise_server_exceptions=True) as c:
            yield c


# ===========================================================================
# 1. API Security & Rate Limiting Tests
# ===========================================================================

class TestRateLimiter:
    def test_rate_limiter_allows_under_limit(self):
        limiter = SlidingWindowRateLimiter(limit_per_minute=5)
        ip = "192.168.1.100"
        for _ in range(5):
            allowed, remaining = limiter.is_allowed(ip)
            assert allowed is True
        # 6th request is blocked
        allowed, remaining = limiter.is_allowed(ip)
        assert allowed is False
        assert remaining == 0

    def test_rate_limiter_isolated_by_ip(self):
        limiter = SlidingWindowRateLimiter(limit_per_minute=2)
        ip1 = "100.64.0.20"
        ip2 = "100.64.0.10"

        assert limiter.is_allowed(ip1)[0] is True
        assert limiter.is_allowed(ip1)[0] is True
        assert limiter.is_allowed(ip1)[0] is False  # ip1 blocked

        # ip2 still has quota
        assert limiter.is_allowed(ip2)[0] is True
        assert limiter.is_allowed(ip2)[0] is True
        assert limiter.is_allowed(ip2)[0] is False


class TestAuthenticationUnit:
    def test_extract_token_bearer_header(self):
        req = MagicMock()
        req.headers = {"Authorization": "Bearer my_secret_token_123"}
        req.query_params = {}
        assert extract_token(req) == "my_secret_token_123"

    def test_extract_token_custom_header(self):
        req = MagicMock()
        req.headers = {"X-JARVIS-API-KEY": "custom_header_token"}
        req.query_params = {}
        assert extract_token(req) == "custom_header_token"

    def test_extract_token_query_param_rejected(self):
        req = MagicMock()
        req.headers = {}
        req.query_params = {"token": "query_token"}
        assert extract_token(req) is None

    def test_extract_token_missing(self):
        req = MagicMock()
        req.headers = {}
        req.query_params = {}
        assert extract_token(req) is None

    def test_is_local_request(self):
        req = MagicMock()
        req.client.host = "127.0.0.1"
        assert is_local_request(req) is True
        req.client.host = "testclient"
        assert is_local_request(req) is True
        req.client.host = "100.64.0.20"  # Remote Tailscale IP (placeholder)
        assert is_local_request(req) is False


# ===========================================================================
# 2. End-to-End Route Protection Tests
# ===========================================================================

class TestEndpointSecurity:
    def test_remote_request_rejected_503_when_key_missing(self, client):
        with (
            patch("api.security.is_local_request", return_value=False),
            patch("api.security.JARVIS_API_KEY", ""),
        ):
            res_cmd = client.post("/command", json={"action": "open_app", "target": "notepad"})
            assert res_cmd.status_code == 503
            assert "not configured" in res_cmd.json()["detail"].lower()

            res_voice = client.post("/voice", json={"transcript": "Jarvis, ouvre Spotify"})
            assert res_voice.status_code == 503

            res_wf = client.post("/api/quick-commands/gaming_mode")
            assert res_wf.status_code == 503

    def test_query_string_token_rejected_on_remote_endpoint(self, client):
        with (
            patch("api.security.is_local_request", return_value=False),
            patch("api.security.JARVIS_API_KEY", "secret_v061_key"),
        ):
            res = client.post(
                "/command?token=secret_v061_key",
                json={"action": "open_app", "target": "notepad"},
            )
            assert res.status_code == 401

    def test_x_jarvis_api_key_header_accepted_on_remote(self, client):
        with (
            patch("api.security.is_local_request", return_value=False),
            patch("api.security.JARVIS_API_KEY", "secret_v061_key"),
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            res = client.post(
                "/command",
                json={"action": "open_app", "target": "notepad"},
                headers={"X-JARVIS-API-KEY": "secret_v061_key"},
            )
            assert res.status_code == 200
            assert res.json()["success"] is True

    def test_local_request_allowed_without_token_by_default(self, client):
        # Default local dev mode: testclient is local, so no 401 even with JARVIS_API_KEY configured
        with (
            patch("api.security.JARVIS_API_KEY", "configured_key_v061"),
            patch("api.security.JARVIS_REQUIRE_AUTH_LOCAL", False),
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            res = client.post("/command", json={"action": "open_app", "target": "notepad"})
            assert res.status_code == 200
            assert res.json()["success"] is True

    def test_local_request_requires_token_when_configured(self, client):
        with (
            patch("api.security.JARVIS_API_KEY", "configured_key_v061"),
            patch("api.security.JARVIS_REQUIRE_AUTH_LOCAL", True),
        ):
            res_unauth = client.post("/command", json={"action": "open_app", "target": "notepad"})
            assert res_unauth.status_code == 401

    def test_remote_request_requires_bearer_token(self, client):
        # Simulate a remote request (e.g. iPhone over Tailscale)
        with (
            patch("api.security.is_local_request", return_value=False),
            patch("api.security.JARVIS_API_KEY", "super_secret_jarvis_key_v06"),
        ):
            # 1. Missing token -> 401
            res1 = client.post("/command", json={"action": "open_app", "target": "notepad"})
            assert res1.status_code == 401
            assert "Unauthorized" in res1.json()["detail"]

            # 2. Invalid token -> 401
            res2 = client.post(
                "/command",
                json={"action": "open_app", "target": "notepad"},
                headers={"Authorization": "Bearer wrong_token"},
            )
            assert res2.status_code == 401
            assert "Invalid" in res2.json()["detail"]

            # 3. Valid Bearer token -> 200
            with (
                patch("actions.apps.Path.exists", return_value=True),
                patch("actions.apps.os.startfile"),
                patch("actions.apps._process_is_running", return_value=True),
            ):
                res3 = client.post(
                    "/command",
                    json={"action": "open_app", "target": "notepad"},
                    headers={"Authorization": "Bearer super_secret_jarvis_key_v06"},
                )
                assert res3.status_code == 200
                assert res3.json()["success"] is True

    def test_voice_endpoint_enforces_auth_on_remote(self, client):
        with (
            patch("api.security.is_local_request", return_value=False),
            patch("api.security.JARVIS_API_KEY", "secret_v06_key"),
        ):
            # Missing token -> 401
            res = client.post("/voice", json={"transcript": "Jarvis, ouvre Spotify"})
            assert res.status_code == 401

            # Valid token -> 200
            with (
                patch("actions.apps.Path.exists", return_value=True),
                patch("actions.apps.os.startfile"),
                patch("actions.apps._process_is_running", return_value=True),
                patch("agent.tts.synthesize_speech_base64", return_value="base64audio"),
            ):
                res2 = client.post(
                    "/voice",
                    json={"transcript": "Jarvis, ouvre Spotify"},
                    headers={"Authorization": "Bearer secret_v06_key"},
                )
                assert res2.status_code == 200
                assert res2.json()["success"] is True

    def test_rate_limit_enforced_on_endpoints(self, client):
        rate_limiter.reset()
        # Set a tiny rate limit of 3 requests
        with patch.object(rate_limiter, "limit", 3):
            for i in range(3):
                r = client.post(
                    "/command",
                    json={"action": "volume_up", "target": ""},
                )
                assert r.status_code == 200

            # 4th request within window -> 429 Too Many Requests
            r_blocked = client.post(
                "/command",
                json={"action": "volume_up", "target": ""},
            )
            assert r_blocked.status_code == 429
            assert "Retry-After" in r_blocked.headers
            assert r_blocked.headers["Retry-After"] == "60"
        rate_limiter.reset()


# ===========================================================================
# 3. System Observability & Telemetry Tests (/status)
# ===========================================================================

class TestObservability:
    def test_status_endpoint_reports_v060_and_rich_telemetry(self, client):
        res = client.get("/status")
        assert res.status_code == 200
        data = res.json()

        # Legacy backward-compatibility assertions
        assert data["status"] == "running"
        assert data["agent"] == "JARVIS"
        assert data["version"] == "0.6.0"
        assert isinstance(data["uptime_seconds"], int)
        assert "open_app" in data["registered_actions"]
        assert "spotify" in data["registered_targets"]

        # V0.6 enriched telemetry fields
        assert "capabilities" in data
        assert "conversational_ai" in data["capabilities"]
        assert "quick_commands" in data["capabilities"]

        assert "llm" in data
        assert data["llm"]["provider"] == "gemini"
        assert "configured" in data["llm"]

        assert "tts" in data
        assert data["tts"]["engine"] == "edge-tts"
        assert "fr-FR-HenriNeural" in data["tts"]["voice"]

        assert "auth" in data
        assert "required_for_remote" in data["auth"]

        assert "network" in data
        assert "tailscale_windows_ip" in data["network"]

        assert "quick_commands" in data
        assert "gaming_mode" in data["quick_commands"]
        assert "good_night" in data["quick_commands"]

    def test_status_never_leaks_api_keys(self, client):
        secret_api_key = "TOP_SECRET_AUTH_KEY_XYZ_999"
        secret_gemini_key = "AIzaSy_FAKE_SECRET_GEMINI_KEY"

        with (
            patch("config.settings.JARVIS_API_KEY", secret_api_key),
            patch("config.settings.JARVIS_LLM_API_KEY", secret_gemini_key),
        ):
            res = client.get("/status")
            body_str = res.text
            assert secret_api_key not in body_str
            assert secret_gemini_key not in body_str

    def test_status_redacts_token_like_model_value(self, client):
        fake_token_in_model = "AbCdEfGhIjKlMnOpQrStUvWxYz1234567890_secret"
        with patch("config.settings.JARVIS_LLM_MODEL", fake_token_in_model):
            res = client.get("/status")
            assert res.status_code == 200
            assert fake_token_in_model not in res.text
            assert res.json()["llm"]["model"] == "redacted-invalid-model"


# ===========================================================================
# 4. Quick Commands & Workflows Tests
# ===========================================================================

class TestQuickCommands:
    def test_list_quick_commands_endpoint(self, client):
        res = client.get("/api/quick-commands")
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        commands = data["commands"]
        assert len(commands) >= 5

        ids = [c["id"] for c in commands]
        assert "gaming_mode" in ids
        assert "focus_mode" in ids
        assert "work_mode" in ids
        assert "music_mode" in ids
        assert "good_night" in ids

    def test_execute_gaming_mode_workflow(self, client):
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            res = client.post("/api/quick-commands/gaming_mode")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["command_id"] == "gaming_mode"
            assert "Mode Jeu" in data["name"]
            assert len(data["steps_executed"]) == 2

    def test_execute_good_night_workflow(self, client):
        with patch("actions.system.lock_workstation", return_value=True):
            res = client.post("/api/quick-commands/good_night")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            assert data["command_id"] == "good_night"
            assert len(data["steps_executed"]) == 3

    def test_execute_unknown_workflow_returns_404(self, client):
        res = client.post("/api/quick-commands/unknown_nonexistent_mode")
        assert res.status_code == 404
        assert "introuvable" in res.json()["detail"]
