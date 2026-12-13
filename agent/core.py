"""
JARVIS — Core Agent (V0.1)

The JarvisAgent owns the ActionRegistry and tracks process-level state
(start time, etc.).  It is instantiated once at startup and injected into
the FastAPI app via app.state so that routes can access it without globals.
"""

import logging
import time

from actions.apps import OpenAppAction
from actions.browser import BrowserOpenAction, BrowserSearchAction, YouTubeSearchAction
from actions.media import (
    MediaControlAction,
    SpotifyPlayAction,
    SpotifySearchAction,
    VolumeAction,
    VK_MEDIA_NEXT_TRACK,
    VK_MEDIA_PLAY_PAUSE,
    VK_MEDIA_PREV_TRACK,
)
from actions.registry import ActionRegistry
from actions.system import SystemLockAction, SystemSleepAction
from agent.planner import AIPlanner
from agent.workflows import WorkflowRegistry

logger = logging.getLogger(__name__)


class JarvisAgent:
    """
    Top-level agent object. Created once at server startup.

    Responsibilities:
      - Build and own the ActionRegistry.
      - Own and initialize the AIPlanner.
      - Track uptime.
      - Provide a clean shutdown hook.
    """

    def __init__(self) -> None:
        self._start_time: float = time.monotonic()
        self.registry: ActionRegistry = ActionRegistry()
        self._register_actions()
        self.workflows: WorkflowRegistry = WorkflowRegistry(action_registry=self.registry)
        self.planner: AIPlanner = AIPlanner(registry=self.registry)
        logger.info("JARVIS Agent initialised with AI Planner and Workflows.")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _register_actions(self) -> None:
        """Register all supported actions. V0.3 includes 12 actions."""
        # 1. Open app
        self.registry.register(OpenAppAction())

        # 2. Spotify & Media
        self.registry.register(SpotifySearchAction())
        self.registry.register(SpotifyPlayAction())
        self.registry.register(MediaControlAction("media_play_pause", VK_MEDIA_PLAY_PAUSE, "Lecture/Pause."))
        self.registry.register(MediaControlAction("media_next", VK_MEDIA_NEXT_TRACK, "Piste suivante."))
        self.registry.register(MediaControlAction("media_previous", VK_MEDIA_PREV_TRACK, "Piste précédente."))

        # 3. Volume
        self.registry.register(VolumeAction("volume_set"))
        self.registry.register(VolumeAction("volume_up"))
        self.registry.register(VolumeAction("volume_down"))

        # 4. Browser & Web Search
        self.registry.register(BrowserOpenAction())
        self.registry.register(BrowserSearchAction())
        self.registry.register(YouTubeSearchAction())

        # 5. System Power & Session (Lock & Sleep only)
        self.registry.register(SystemLockAction())
        self.registry.register(SystemSleepAction())

        logger.debug("Action registration complete: %s", self.registry.registered_actions)


    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    @property
    def uptime_seconds(self) -> float:
        return time.monotonic() - self._start_time

    def shutdown(self) -> None:
        """Graceful shutdown hook — reserved for future cleanup."""
        logger.info("JARVIS Agent shutting down.")
