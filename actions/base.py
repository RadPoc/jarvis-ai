"""
JARVIS — Base Action (V0.1)

Defines the contract every concrete action must fulfill.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ActionResult:
    """Structured return value from any action execution."""
    success: bool
    message: str
    error: str | None = None
    extra: dict | None = None  # reserved for future use (e.g. app state)


class BaseAction(ABC):
    """
    Abstract base class for all JARVIS actions.

    Subclasses must implement:
        - action_name (str)  — the identifier used in the API payload
        - execute(target)    — performs the action and returns ActionResult
        - validate(target)   — returns True if the target is allowed
    """

    @property
    @abstractmethod
    def action_name(self) -> str:
        """Unique string identifier for this action, e.g. 'open_app'."""
        ...

    @abstractmethod
    def validate(self, target: str = "", **params) -> bool:
        """Return True if *target* and *params* are allowed for this action."""
        ...

    @abstractmethod
    def execute(self, target: str = "", **params) -> ActionResult:
        """Execute the action and return a structured result."""
        ...

