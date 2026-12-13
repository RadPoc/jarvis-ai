"""
JARVIS — ActionRegistry (V0.1)

Central allowlist and dispatch table for all registered actions.

Design:
  - Actions must be explicitly registered via register().
  - Any action/target combination not in the registry is rejected.
  - This is the ONLY place the API layer resolves action names to
    concrete handlers — the API never imports action classes directly.
"""

import logging

from actions.base import ActionResult, BaseAction

logger = logging.getLogger(__name__)


class ActionRegistry:
    """
    Maintains a map of action_name → BaseAction instance.

    Usage:
        registry = ActionRegistry()
        registry.register(OpenAppAction())
        result = registry.dispatch("open_app", "spotify")
    """

    def __init__(self) -> None:
        self._actions: dict[str, BaseAction] = {}

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------

    def register(self, action: BaseAction) -> None:
        """Register a concrete action handler."""
        if action.action_name in self._actions:
            logger.warning("Action '%s' is already registered — overwriting.", action.action_name)
        self._actions[action.action_name] = action
        logger.debug("Registered action: '%s'", action.action_name)

    # ------------------------------------------------------------------
    # Introspection (used by /status endpoint)
    # ------------------------------------------------------------------

    @property
    def registered_actions(self) -> list[str]:
        return sorted(self._actions.keys())

    def registered_targets(self, action_name: str) -> list[str]:
        """Return allowed targets for a given action, or [] if unknown."""
        action = self._actions.get(action_name)
        if action is None:
            return []
        # BaseAction subclasses may optionally expose allowed_targets()
        if hasattr(action, "allowed_targets"):
            return action.allowed_targets()
        return []

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------

    def dispatch(self, action_name: str, target: str = "", **params) -> ActionResult:
        """
        Look up and execute the requested action.

        Returns an ActionResult.  Never raises — errors are returned as
        ActionResult(success=False, ...) so the API layer always gets a
        structured value.
        """
        action = self._actions.get(action_name.lower().strip())

        if action is None:
            logger.warning("Unknown action requested: '%s'", action_name)
            return ActionResult(
                success=False,
                message="",
                error=(
                    f"Unknown action '{action_name}'. "
                    f"Registered actions: {self.registered_actions}"
                ),
            )

        logger.info("Dispatching action='%s' target='%s' params=%s", action_name, target, params)
        return action.execute(target=target, **params)

