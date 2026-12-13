"""
Tests for JARVIS System Session & Power Actions (V0.3.3)
Verifies:
  - SystemLockAction execution & error handling (mocked)
  - SystemSleepAction execution & error handling (mocked)
  - Planner support for system_lock and system_sleep
  - Deterministic fallback mapping for "verrouille" and "en veille"
  - API /command endpoint with system_lock and system_sleep
"""

from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from actions.system import SystemLockAction, SystemSleepAction, lock_workstation, set_system_sleep
from agent.core import JarvisAgent
from agent.planner import AIPlanner, ActionPlan, ActionItem
from intent.mapper import map_intent
from api.server import create_app


# ---------------------------------------------------------------------------
# Unit tests for Action classes
# ---------------------------------------------------------------------------

class TestSystemActions:
    def test_system_lock_action_success(self):
        action = SystemLockAction()
        assert action.action_name == "system_lock"
        assert action.validate() is True

        with patch("actions.system.lock_workstation", return_value=True):
            result = action.execute()
            assert result.success is True
            assert "verrouillée" in result.message

    def test_system_lock_action_failure(self):
        action = SystemLockAction()
        with patch("actions.system.lock_workstation", return_value=False):
            result = action.execute()
            assert result.success is False
            assert "Impossible de verrouiller" in result.error

    def test_system_sleep_action_success(self):
        action = SystemSleepAction()
        assert action.action_name == "system_sleep"
        assert action.validate() is True

        with patch("actions.system.set_system_sleep", return_value=True):
            result = action.execute()
            assert result.success is True
            assert "veille" in result.message

    def test_system_sleep_action_failure(self):
        action = SystemSleepAction()
        with patch("actions.system.set_system_sleep", return_value=False):
            result = action.execute()
            assert result.success is False
            assert "Impossible de mettre le PC en veille" in result.error


# ---------------------------------------------------------------------------
# Helper function ctypes mocking
# ---------------------------------------------------------------------------

class TestCtypesWrappers:
    def test_lock_workstation_calls_ctypes(self):
        mock_user32 = MagicMock()
        mock_user32.LockWorkStation.return_value = 1
        with patch("ctypes.windll.user32", mock_user32, create=True):
            assert lock_workstation() is True
            mock_user32.LockWorkStation.assert_called_once()

    def test_set_system_sleep_calls_ctypes(self):
        mock_powrprof = MagicMock()
        mock_powrprof.SetSuspendState.return_value = 1
        with patch("ctypes.windll.powrprof", mock_powrprof, create=True):
            assert set_system_sleep() is True
            mock_powrprof.SetSuspendState.assert_called_once_with(0, 0, 0)


# ---------------------------------------------------------------------------
# Intent Mapper (Deterministic Fallback)
# ---------------------------------------------------------------------------

class TestSystemIntentMapping:
    @pytest.mark.parametrize(
        "phrase",
        [
            "verrouille le pc",
            "verrouille l'ordinateur",
            "verrouille",
            "verrouiller",
            "lock the pc",
            "hey jarvis, verrouille",
        ],
    )
    def test_maps_to_system_lock(self, phrase: str):
        mapped = map_intent(phrase)
        assert mapped is not None
        assert mapped.action == "system_lock"

    @pytest.mark.parametrize(
        "phrase",
        [
            "mets le pc en veille",
            "mets en veille",
            "mettre en veille",
            "passe en veille",
            "mode veille",
            "sleep the pc",
            "hey jarvis, mets le pc en veille",
        ],
    )
    def test_maps_to_system_sleep(self, phrase: str):
        mapped = map_intent(phrase)
        assert mapped is not None
        assert mapped.action == "system_sleep"


# ---------------------------------------------------------------------------
# Planner & Pydantic Validation
# ---------------------------------------------------------------------------

class TestSystemPlannerValidation:
    def test_action_item_allows_system_lock(self):
        item = ActionItem(action="system_lock")
        assert item.action == "system_lock"
        assert item.target is None

    def test_action_item_allows_system_sleep(self):
        item = ActionItem(action="system_sleep")
        assert item.action == "system_sleep"
        assert item.target is None

    def test_planner_executes_system_lock(self):
        agent = JarvisAgent()
        with patch("actions.system.lock_workstation", return_value=True):
            plan = ActionPlan(actions=[ActionItem(action="system_lock")])
            result = agent.planner.execute_plan(plan, transcript="verrouille le pc")
            assert result.success is True
            assert "verrouillée" in result.message

    def test_planner_executes_system_sleep(self):
        agent = JarvisAgent()
        with patch("actions.system.set_system_sleep", return_value=True):
            plan = ActionPlan(actions=[ActionItem(action="system_sleep")])
            result = agent.planner.execute_plan(plan, transcript="mets en veille")
            assert result.success is True
            assert "veille" in result.message


# ---------------------------------------------------------------------------
# API /command Endpoint Integration
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c


class TestSystemCommandEndpoints:
    def test_command_system_lock(self, client: TestClient):
        with patch("actions.system.lock_workstation", return_value=True):
            response = client.post("/command", json={"action": "system_lock", "target": ""})
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["action"] == "system_lock"

    def test_command_system_sleep(self, client: TestClient):
        with patch("actions.system.set_system_sleep", return_value=True):
            response = client.post("/command", json={"action": "system_sleep", "target": ""})
            assert response.status_code == 200
            data = response.json()
            assert data["success"] is True
            assert data["action"] == "system_sleep"
