"""
JARVIS — System Session & Power Actions (V0.3.3)

Implements system-level session and power controls:
  - system_lock: Locks the Windows workstation session immediately.
  - system_sleep: Puts the system into sleep (suspend to RAM, S3).

Security:
  - No shell commands or cmd/powershell execution.
  - Direct Win32 APIs via ctypes: user32.LockWorkStation and powrprof.SetSuspendState.
  - Strictly limited to workstation locking and sleep (no shutdown or reboot).
"""

import ctypes
import logging
from actions.base import ActionResult, BaseAction

logger = logging.getLogger(__name__)


def lock_workstation() -> bool:
    """Lock the Windows workstation using user32.LockWorkStation."""
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "user32"):
            res = ctypes.windll.user32.LockWorkStation()
            return bool(res)
    except Exception as exc:
        logger.exception("LockWorkStation failed: %s", exc)
    return False


def set_system_sleep() -> bool:
    """Put Windows into sleep mode (suspend) using powrprof.SetSuspendState(0, 0, 0)."""
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "powrprof"):
            # SetSuspendState(bHibernate=0, bForce=0, bWakeupEventsDisabled=0)
            res = ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
            return bool(res)
    except Exception as exc:
        logger.exception("SetSuspendState failed: %s", exc)
    return False


class SystemLockAction(BaseAction):
    """Locks the current Windows workstation session."""

    @property
    def action_name(self) -> str:
        return "system_lock"

    def validate(self, target: str = "", **params) -> bool:
        return True

    def execute(self, target: str = "", **params) -> ActionResult:
        logger.info("Executing system_lock")
        ok = lock_workstation()
        if ok:
            return ActionResult(
                success=True,
                message="Session Windows verrouillée.",
            )
        return ActionResult(
            success=False,
            message="",
            error="Impossible de verrouiller la session Windows.",
        )


class SystemSleepAction(BaseAction):
    """Puts Windows into sleep (suspend to RAM) mode."""

    @property
    def action_name(self) -> str:
        return "system_sleep"

    def validate(self, target: str = "", **params) -> bool:
        return True

    def execute(self, target: str = "", **params) -> ActionResult:
        logger.info("Executing system_sleep")
        ok = set_system_sleep()
        if ok:
            return ActionResult(
                success=True,
                message="Mise en veille du PC effectuée.",
            )
        return ActionResult(
            success=False,
            message="",
            error="Impossible de mettre le PC en veille.",
        )
