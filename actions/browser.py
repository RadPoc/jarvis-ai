"""
JARVIS — Browser & Web Search Actions (V0.3)

Implements web browser navigation and search:
  - browser_open: Open a strictly validated web URL
  - browser_search: Search Google
  - youtube_search: Search YouTube

Security:
  - URLs MUST strictly use http:// or https://.
  - file://, javascript:, data:, and shell metacharacters are strictly rejected.
  - Queries are properly URL-encoded before browser launch.
"""

import logging
import os
from pathlib import Path
import subprocess
import urllib.parse
import webbrowser
from actions.base import ActionResult, BaseAction

logger = logging.getLogger(__name__)


def is_safe_url(url: str) -> bool:
    """Validate that a URL is safe to open in a web browser."""
    if not url or not isinstance(url, str):
        return False
    url = url.strip()
    # Reject shell metacharacters or dangerous patterns
    if any(c in url for c in ['"', "'", "`", "$", ";", "|", "&", "<", ">", "\n", "\r"]):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ("http", "https"):
            return False
        if not parsed.netloc:
            return False
        return True
    except Exception:
        return False


def _open_url(url: str) -> None:
    """
    Opens a URL in the browser.
    Prefers Opera if installed on this system, otherwise uses system default.
    """
    import time
    from actions.window import (
        bring_window_to_foreground,
        open_url_in_running_browser,
    )

    local_app_data = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
    opera_exe = Path(local_app_data) / "Programs" / "Opera" / "opera.exe"

    if opera_exe.exists():
        # 1. If Opera is already running on the desktop, open a new tab directly
        # This completely bypasses Chromium ProcessSingleton lockfile errors.
        if open_url_in_running_browser(url, ["opera"]):
            logger.info("Opened URL directly in active Opera window: %s", url)
            return

        # 2. Otherwise launch Opera executable fresh
        try:
            logger.info("Launching Opera executable with URL: %s", url)
            subprocess.Popen([str(opera_exe), url])
            time.sleep(0.5)
            bring_window_to_foreground(["opera"])
            return
        except Exception as exc:
            logger.warning("Failed to open via Opera executable (%s); falling back to webbrowser.", exc)

    webbrowser.open(url)
    time.sleep(0.5)
    bring_window_to_foreground(["opera", "edge", "chrome", "firefox"])



class BrowserOpenAction(BaseAction):
    """Opens a validated HTTP/HTTPS URL in the default web browser."""

    @property
    def action_name(self) -> str:
        return "browser_open"

    def validate(self, target: str = "", **params) -> bool:
        url = params.get("url") or target
        return is_safe_url(url)

    def execute(self, target: str = "", **params) -> ActionResult:
        url = (params.get("url") or target).strip()
        if not self.validate(target, **params):
            logger.warning("Rejected unsafe browser_open URL: %s", url)
            return ActionResult(
                success=False,
                message="",
                error=f"URL invalide ou non sécurisée (seuls http:// et https:// sont autorisés): '{url}'",
            )

        logger.info("Executing browser_open url='%s'", url)
        try:
            _open_url(url)
            return ActionResult(success=True, message=f"URL ouverte dans le navigateur: {url}")
        except Exception as exc:
            logger.exception("Error in browser_open")
            return ActionResult(success=False, message="", error=f"Erreur lors de l'ouverture du navigateur: {exc}")


class BrowserSearchAction(BaseAction):
    """Searches the web via Google in the default browser."""

    @property
    def action_name(self) -> str:
        return "browser_search"

    def validate(self, target: str = "", **params) -> bool:
        query = params.get("query") or target
        return bool(query and isinstance(query, str) and query.strip())

    def execute(self, target: str = "", **params) -> ActionResult:
        query = (params.get("query") or target).strip()
        if not self.validate(target, **params):
            return ActionResult(success=False, message="", error="Requête de recherche web vide.")

        safe_q = urllib.parse.quote_plus(query)
        search_url = f"https://www.google.com/search?q={safe_q}"
        logger.info("Executing browser_search query='%s' url='%s'", query, search_url)

        try:
            _open_url(search_url)
            return ActionResult(success=True, message=f"Recherche Google lancée pour « {query} ».")
        except Exception as exc:
            logger.exception("Error in browser_search")
            return ActionResult(success=False, message="", error=f"Erreur de recherche navigateur: {exc}")


class YouTubeSearchAction(BaseAction):
    """Searches YouTube in the default browser."""

    @property
    def action_name(self) -> str:
        return "youtube_search"

    def validate(self, target: str = "", **params) -> bool:
        query = params.get("query") or target
        return bool(query and isinstance(query, str) and query.strip())

    def execute(self, target: str = "", **params) -> ActionResult:
        query = (params.get("query") or target).strip()
        if not self.validate(target, **params):
            return ActionResult(success=False, message="", error="Requête de recherche YouTube vide.")

        safe_q = urllib.parse.quote_plus(query)
        search_url = f"https://www.youtube.com/results?search_query={safe_q}"
        logger.info("Executing youtube_search query='%s' url='%s'", query, search_url)

        try:
            _open_url(search_url)
            return ActionResult(success=True, message=f"Recherche YouTube lancée pour « {query} ».")
        except Exception as exc:
            logger.exception("Error in youtube_search")
            return ActionResult(success=False, message="", error=f"Erreur de recherche YouTube: {exc}")
