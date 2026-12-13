"""
JARVIS — Media & Volume Actions (V0.3)

Implements media and audio controls:
  - spotify_search: Search Spotify for tracks/artists
  - spotify_play: Launch and play a song/artist in Spotify
  - media_play_pause: Toggle media playback (play/pause)
  - media_next: Skip to next track
  - media_previous: Return to previous track
  - volume_set: Set system volume (0-100)
  - volume_up: Increase system volume
  - volume_down: Decrease system volume

Security:
  - No shell commands or arbitrary subprocess invocations.
  - Spotify uses official URI scheme (spotify:search:...).
  - Media keys use Windows user32 keybd_event API directly via ctypes.
"""

import ctypes
import logging
import os
import time
import urllib.parse
from actions.base import ActionResult, BaseAction

logger = logging.getLogger(__name__)

# Windows Virtual Key Codes
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


def _send_virtual_key(vk_code: int) -> bool:
    """Send a key down + key up event via Windows user32."""
    try:
        if hasattr(ctypes, "windll") and hasattr(ctypes.windll, "user32"):
            user32 = ctypes.windll.user32
            user32.keybd_event(vk_code, 0, 0, 0)       # Key down
            time.sleep(0.05)
            user32.keybd_event(vk_code, 0, 2, 0)       # Key up (KEYEVENTF_KEYUP = 2)
            return True
    except Exception as exc:
        logger.error("Failed to send virtual key 0x%X: %s", vk_code, exc)
    return False


# ===========================================================================
# Spotify Actions
# ===========================================================================


class SpotifySearchAction(BaseAction):
    """Searches Spotify for a query using the native spotify: URI scheme."""

    @property
    def action_name(self) -> str:
        return "spotify_search"

    def validate(self, target: str = "", **params) -> bool:
        query = params.get("query") or target
        return bool(query and isinstance(query, str) and query.strip())

    def execute(self, target: str = "", **params) -> ActionResult:
        query = (params.get("query") or target).strip()
        if not self.validate(target, **params):
            return ActionResult(success=False, message="", error="Requête de recherche Spotify vide.")

        safe_query = urllib.parse.quote(query)
        uri = f"spotify:search:{safe_query}"
        logger.info("Executing spotify_search query='%s' uri='%s'", query, uri)

        try:
            os.startfile(uri)
            return ActionResult(
                success=True,
                message=f"Recherche Spotify lancée pour « {query} ».",
                extra={"query": query, "uri": uri},
            )
        except Exception as exc:
            logger.exception("Error executing spotify_search")
            return ActionResult(success=False, message="", error=f"Impossible d'ouvrir Spotify: {exc}")


class SpotifyPlayAction(BaseAction):
    """Opens Spotify with a song search and initiates playback."""

    @property
    def action_name(self) -> str:
        return "spotify_play"

    def validate(self, target: str = "", **params) -> bool:
        song = params.get("song") or target
        return bool(song and isinstance(song, str) and song.strip())

    def execute(self, target: str = "", **params) -> ActionResult:
        song = (params.get("song") or target).strip()
        artist = (params.get("artist") or "").strip()

        if not song:
            return ActionResult(success=False, message="", error="Nom du morceau manquant pour la lecture Spotify.")

        query = f"{song} {artist}".strip() if artist else song
        safe_query = urllib.parse.quote(query)
        uri = f"spotify:search:{safe_query}"
        logger.info("Executing spotify_play song='%s' artist='%s' uri='%s'", song, artist, uri)

        try:
            os.startfile(uri)
            # Give Spotify time to focus, then send media play/pause key to start playback
            time.sleep(1.0)
            _send_virtual_key(VK_MEDIA_PLAY_PAUSE)

            desc = f"« {song} » de {artist}" if artist else f"« {song} »"
            return ActionResult(
                success=True,
                message=f"Lecture Spotify lancée pour {desc}.",
                extra={"song": song, "artist": artist, "query": query},
            )
        except Exception as exc:
            logger.exception("Error executing spotify_play")
            return ActionResult(success=False, message="", error=f"Impossible de lancer la lecture Spotify: {exc}")


# ===========================================================================
# Media Playback Controls
# ===========================================================================


class MediaControlAction(BaseAction):
    """Controls media playback: play/pause, next, previous track."""

    def __init__(self, action_name: str, vk_code: int, label: str):
        self._action_name = action_name
        self._vk_code = vk_code
        self._label = label

    @property
    def action_name(self) -> str:
        return self._action_name

    def validate(self, target: str = "", **params) -> bool:
        return True

    def execute(self, target: str = "", **params) -> ActionResult:
        logger.info("Executing %s", self.action_name)
        ok = _send_virtual_key(self._vk_code)
        if ok:
            return ActionResult(success=True, message=self._label)
        return ActionResult(success=False, message="", error=f"Échec de l'action média {self.action_name}")


# ===========================================================================
# Volume Controls
# ===========================================================================


class VolumeAction(BaseAction):
    """Controls system volume: set, increase, or decrease."""

    def __init__(self, mode: str):
        """mode: 'volume_set' | 'volume_up' | 'volume_down'"""
        self._mode = mode

    @property
    def action_name(self) -> str:
        return self._mode

    def validate(self, target: str = "", **params) -> bool:
        if self._mode == "volume_set":
            level = params.get("level")
            if level is None and target.isdigit():
                level = int(target)
            return level is not None and 0 <= int(level) <= 100
        return True

    def execute(self, target: str = "", **params) -> ActionResult:
        logger.info("Executing %s with params=%s target='%s'", self.action_name, params, target)

        if self._mode == "volume_up":
            step = int(params.get("step") or 5)
            clicks = max(1, step // 2)
            for _ in range(clicks):
                _send_virtual_key(VK_VOLUME_UP)
            return ActionResult(success=True, message=f"Volume augmenté (+{step}%).")

        elif self._mode == "volume_down":
            step = int(params.get("step") or 5)
            clicks = max(1, step // 2)
            for _ in range(clicks):
                _send_virtual_key(VK_VOLUME_DOWN)
            return ActionResult(success=True, message=f"Volume diminué (-{step}%).")

        elif self._mode == "volume_set":
            raw_level = params.get("level")
            if raw_level is None and target.isdigit():
                raw_level = int(target)
            if raw_level is None:
                return ActionResult(success=False, message="", error="Niveau de volume invalide (0-100 requis).")

            level = max(0, min(100, int(raw_level)))
            # Reset to 0 by pressing VOLUME_DOWN 50 times (each is 2%), then increase
            for _ in range(50):
                _send_virtual_key(VK_VOLUME_DOWN)
            up_clicks = level // 2
            for _ in range(up_clicks):
                _send_virtual_key(VK_VOLUME_UP)

            return ActionResult(success=True, message=f"Volume réglé à {level}%.")

        return ActionResult(success=False, message="", error=f"Mode volume inconnu: {self._mode}")
