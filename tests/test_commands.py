"""
JARVIS — Test Suite (V0.2.2)

Tests cover:
  1. ActionRegistry — registration, dispatch, allowlist enforcement
  2. OpenAppAction  — validate(), execute() with mocked os.startfile + process check
  3. API endpoints  — /health, /status, /command (happy + error paths)

Launch mechanism changed in V0.2.2:
  subprocess.Popen → os.startfile() + _process_is_running() verification.
  All tests mock both os.startfile and _process_is_running.

Run with:
    pytest tests/ -v
"""

from unittest.mock import MagicMock, call, patch

import pytest
from fastapi.testclient import TestClient

from actions.apps import OpenAppAction
from actions.base import ActionResult
from actions.registry import ActionRegistry
from api.server import create_app

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def registry() -> ActionRegistry:
    """Fresh ActionRegistry with OpenAppAction registered."""
    r = ActionRegistry()
    r.register(OpenAppAction())
    return r


@pytest.fixture()
def client():
    """FastAPI TestClient — uses the real app with mocked OS calls."""
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


# ---------------------------------------------------------------------------
# ActionRegistry tests
# ---------------------------------------------------------------------------


class TestActionRegistry:
    def test_registered_actions_includes_open_app(self, registry: ActionRegistry):
        assert "open_app" in registry.registered_actions

    def test_registered_targets_for_open_app(self, registry: ActionRegistry):
        targets = registry.registered_targets("open_app")
        assert "spotify" in targets
        assert "chrome" in targets
        assert "notepad" in targets
        assert "calculator" in targets
        assert "edge" in targets  # added in V0.2.1

    def test_unknown_action_returns_failure(self, registry: ActionRegistry):
        result = registry.dispatch("run_shell", "rm -rf /")
        assert result.success is False
        assert "Unknown action" in (result.error or "")

    def test_dispatch_unknown_target_returns_failure(self, registry: ActionRegistry):
        result = registry.dispatch("open_app", "winamp")
        assert result.success is False

    def test_registered_targets_unknown_action(self, registry: ActionRegistry):
        assert registry.registered_targets("nonexistent") == []


# ---------------------------------------------------------------------------
# OpenAppAction tests
# ---------------------------------------------------------------------------


class TestOpenAppAction:
    def test_validate_known_targets(self):
        action = OpenAppAction()
        for target in ("spotify", "chrome", "notepad", "calculator", "edge"):
            assert action.validate(target) is True

    def test_validate_unknown_target(self):
        action = OpenAppAction()
        assert action.validate("winamp") is False
        assert action.validate("cmd") is False
        assert action.validate("powershell") is False

    def test_validate_is_case_insensitive(self):
        action = OpenAppAction()
        assert action.validate("Spotify") is True
        assert action.validate("CHROME") is True

    def test_execute_unknown_target_returns_error(self):
        action = OpenAppAction()
        result = action.execute("winamp")
        assert result.success is False
        assert "Unknown target" in (result.error or "")

    def test_execute_missing_exe_returns_error(self):
        action = OpenAppAction()
        with patch("actions.apps.Path.exists", return_value=False):
            result = action.execute("notepad")
        assert result.success is False
        assert "not found" in (result.error or "").lower()

    def test_execute_launches_via_startfile_on_success(self):
        """V0.2.2: uses os.startfile(), not subprocess.Popen."""
        action = OpenAppAction()
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile") as mock_sf,
            patch("actions.apps._process_is_running", return_value=True),
        ):
            result = action.execute("notepad")

        assert result.success is True
        mock_sf.assert_called_once()
        # Verify the path passed to startfile comes from the allowlist (not from user input)
        called_path = mock_sf.call_args[0][0]
        assert "notepad" in called_path.lower()

    def test_execute_success_requires_process_verification(self):
        """
        Critical regression guard: success=True ONLY if _process_is_running() returns True.
        If the process is not running after launch, success must be False.
        """
        action = OpenAppAction()
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=False),
        ):
            result = action.execute("spotify")

        # Even though startfile() was called, process wasn't found → failure
        assert result.success is False
        assert result.error is not None
        assert "process was not found" in (result.error or "").lower()

    def test_execute_success_true_when_process_running(self):
        """success=True when startfile succeeds AND process is verified running."""
        action = OpenAppAction()
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile"),
            patch("actions.apps._process_is_running", return_value=True),
        ):
            result = action.execute("spotify")

        assert result.success is True
        assert result.error is None

    def test_execute_oserror_from_startfile_returns_failure(self):
        """If os.startfile() raises OSError, return success=False."""
        action = OpenAppAction()
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile", side_effect=OSError("No association")),
        ):
            result = action.execute("notepad")
        assert result.success is False
        assert "OS refused" in (result.error or "") or "refused" in (result.error or "").lower()

    def test_execute_unexpected_exception_returns_failure(self):
        """Any unexpected exception from startfile → success=False."""
        action = OpenAppAction()
        with (
            patch("actions.apps.Path.exists", return_value=True),
            patch("actions.apps.os.startfile", side_effect=RuntimeError("mystery")),
        ):
            result = action.execute("calculator")
        assert result.success is False

    def test_no_user_input_reaches_os(self):
        """
        Security: the path passed to os.startfile must come from APP_ALLOWLIST,
        never from user-supplied data.
        Attempt injection via target — must be rejected before startfile is called.
        """
        action = OpenAppAction()
        with patch("actions.apps.os.startfile") as mock_sf:
            # These are all invalid targets that should be rejected by validate()
            for bad in ["malware.exe", "notepad; rm -rf /", "../../evil", "cmd"]:
                result = action.execute(bad)
                assert result.success is False, f"Security failure: '{bad}' was accepted"
            mock_sf.assert_not_called()


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------


def _success_mocks():
    """Context managers that mock a successful app launch for API tests."""
    return (
        patch("actions.apps.Path.exists", return_value=True),
        patch("actions.apps.os.startfile"),
        patch("actions.apps._process_is_running", return_value=True),
    )


class TestHealthEndpoint:
    def test_health_returns_200(self, client: TestClient):
        response = client.get("/health")
        assert response.status_code == 200

    def test_health_body(self, client: TestClient):
        data = client.get("/health").json()
        assert data["status"] == "ok"
        assert data["agent"] == "JARVIS"
        assert "version" in data

    def test_status_returns_200(self, client: TestClient):
        response = client.get("/status")
        assert response.status_code == 200

    def test_status_body(self, client: TestClient):
        data = client.get("/status").json()
        assert data["status"] == "running"
        assert "open_app" in data["registered_actions"]
        assert "spotify" in data["registered_targets"]
        assert "uptime_seconds" in data


class TestCommandEndpoint:
    def test_valid_command_returns_200(self, client: TestClient):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            response = client.post("/command", json={"action": "open_app", "target": "notepad"})
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["action"] == "open_app"
        assert data["target"] == "notepad"

    def test_success_false_when_process_not_running(self, client: TestClient):
        """
        Regression: /command must return success=False if the process was not
        confirmed running after startfile() — even if startfile() didn't throw.
        """
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=False):
            response = client.post("/command", json={"action": "open_app", "target": "notepad"})
        assert response.status_code == 400
        data = response.json()
        assert data["success"] is False

    def test_unknown_action_returns_400(self, client: TestClient):
        response = client.post("/command", json={"action": "run_shell", "target": "anything"})
        assert response.status_code == 400
        data = response.json()
        assert data["success"] is False
        assert "Unknown action" in (data["error"] or "")

    def test_unknown_target_returns_400(self, client: TestClient):
        response = client.post("/command", json={"action": "open_app", "target": "winamp"})
        assert response.status_code == 400
        data = response.json()
        assert data["success"] is False

    def test_missing_fields_returns_422(self, client: TestClient):
        """Pydantic should reject requests missing required fields."""
        response = client.post("/command", json={"action": "open_app"})
        assert response.status_code == 422

    def test_command_is_case_insensitive(self, client: TestClient):
        with patch("actions.apps.Path.exists", return_value=True), \
             patch("actions.apps.os.startfile"), \
             patch("actions.apps._process_is_running", return_value=True):
            response = client.post("/command", json={"action": "Open_App", "target": "Spotify"})
        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_arbitrary_shell_command_rejected(self, client: TestClient):
        """Confirm the API never accepts arbitrary shell strings."""
        dangerous_payloads = [
            {"action": "shell", "target": "rm -rf /"},
            {"action": "exec", "target": "powershell"},
            {"action": "run", "target": "cmd /c dir"},
        ]
        for payload in dangerous_payloads:
            resp = client.post("/command", json=payload)
            assert resp.status_code == 400
            assert resp.json()["success"] is False
