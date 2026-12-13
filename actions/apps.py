"""
JARVIS — OpenAppAction (V0.2.2)

Safely launches an allowlisted Windows application.

Security model:
  - The client sends a *target* key (e.g. "spotify").
  - The key is validated against APP_ALLOWLIST in config/settings.py.
  - Only the hardcoded path is ever passed to the OS launcher.
  - No client-supplied string ever reaches the shell or OS.

Launch strategy (V0.2.2):
  Previous versions used subprocess.Popen([exe], shell=False).
  This breaks for two categories of apps:

  1. UWP / Windows Store apps (e.g. Spotify):
     The .exe in WindowsApps is a stub that exits immediately (returncode=0)
     while activating the real UWP package. Popen().poll() returns 0 instantly,
     making naive "process still running?" checks report failure for apps that
     DID launch.

  2. Single-instance apps (e.g. Edge, Chrome):
     When already running, these apps forward to the existing instance and exit
     the new subprocess (returncode != 0). Popen() "fails" even though the
     window appeared.

  Solution: os.startfile(path) — uses the Windows Shell to perform the launch.
  This is the same as double-clicking in Explorer:
    - Handles UWP activation correctly via the App Execution Alias.
    - Handles single-instance forwarding correctly.
    - Does NOT use shell=True, so no shell injection is possible.
    - The path comes exclusively from the server-side APP_ALLOWLIST.

  os.startfile() is synchronous in the sense that it returns after initiating
  the launch. The actual application window appears asynchronously (as it always
  does when double-clicking). We verify the launch by checking for any exception
  from startfile() itself, not by polling the child process.
"""

import logging
import os
import subprocess
import time
from pathlib import Path

from actions.base import ActionResult, BaseAction
from config.settings import APP_ALLOWLIST

logger = logging.getLogger(__name__)

# Apps whose real process name differs from the key.
# Used for post-launch process existence verification.
# These are the actual process names as seen in Task Manager / tasklist.
# UWP apps (Spotify, Calculator) have different process names from their stub .exe.
_PROCESS_NAME: dict[str, str] = {
    "spotify":    "Spotify",
    "chrome":     "msedge",         # Chrome→Edge on this machine
    "edge":       "msedge",
    "notepad":    "notepad",
    "calculator": "CalculatorApp",  # Windows 11 Calculator UWP
    "opera":      "opera",
}


def _process_is_running(process_name: str) -> bool:
    """Check whether a process with the given name is running (Windows only)."""
    try:
        output = subprocess.check_output(
            ["tasklist", "/FI", f"IMAGENAME eq {process_name}.exe", "/NH"],
            stderr=subprocess.DEVNULL,
            timeout=3,
        ).decode(errors="ignore")
        return process_name.lower() in output.lower()
    except Exception:
        return False


class OpenAppAction(BaseAction):
    """Opens an allowlisted application on Windows using os.startfile()."""

    @property
    def action_name(self) -> str:
        return "open_app"

    def validate(self, target: str = "", **params) -> bool:
        return target.lower().strip() in APP_ALLOWLIST

    def allowed_targets(self) -> list[str]:
        return sorted(APP_ALLOWLIST.keys())

    def execute(self, target: str = "", **params) -> ActionResult:
        target = target.lower().strip()

        # ── 1. Allowlist check ───────────────────────────────────────────────
        if not self.validate(target):
            return ActionResult(
                success=False,
                message="",
                error=(
                    f"Unknown target '{target}' for action '{self.action_name}'. "
                    f"Allowed targets: {self.allowed_targets()}"
                ),
            )

        exe_path = Path(APP_ALLOWLIST[target])

        logger.info(
            "OpenAppAction — target='%s' exe='%s' exists=%s",
            target, exe_path, exe_path.exists(),
        )

        # ── 2. Path existence check ──────────────────────────────────────────
        if not exe_path.exists():
            logger.warning(
                "Executable not found: target='%s' path='%s'", target, exe_path
            )
            return ActionResult(
                success=False,
                message="",
                error=(
                    f"Executable for '{target}' not found at '{exe_path}'. "
                    "Please verify the path in config/settings.py."
                ),
            )

        # ── 3. Launch via os.startfile() ─────────────────────────────────────
        try:
            from actions.window import bring_window_to_foreground

            if target == "calculator":
                try:
                    os.startfile("calculator:")
                    time.sleep(0.5)
                    bring_window_to_foreground(["calculat", "calc"])
                    return ActionResult(success=True, message="'calculator' lancé avec succès.")
                except Exception:
                    pass

            os.startfile(str(exe_path))
            logger.info(
                "os.startfile() called: target='%s' path='%s'", target, exe_path
            )
        except OSError as exc:
            # startfile raises OSError if the file can't be executed
            logger.error(
                "os.startfile() failed: target='%s' path='%s' error='%s'",
                target, exe_path, exc,
            )
            return ActionResult(
                success=False,
                message="",
                error=f"OS refused to launch '{target}': {exc}",
            )
        except Exception as exc:
            logger.exception("Unexpected error launching '%s'", target)
            return ActionResult(
                success=False,
                message="",
                error=f"Unexpected error launching '{target}': {exc}",
            )

        # ── 4. Post-launch verification & Foreground activation ───────────────
        process_name = _PROCESS_NAME.get(target)
        verified = True  # default: assume success if we can't check

        if process_name:
            time.sleep(0.8)  # give the app time to appear in tasklist
            verified = _process_is_running(process_name)
            logger.info(
                "Post-launch verification: target='%s' process='%s' running=%s",
                target, process_name, verified,
            )

        if not verified:
            return ActionResult(
                success=False,
                message="",
                error=(
                    f"'{target}' was launched but the process was not found "
                    "shortly after. The application may have crashed on startup."
                ),
            )

        # Attempt to bring window to the front
        from actions.window import bring_window_to_foreground
        keywords = [target]
        if process_name:
            keywords.append(process_name)
        if target == "notepad":
            keywords.extend(["bloc-notes", "notepad"])
        bring_window_to_foreground(keywords)

        return ActionResult(
            success=True,
            message=f"'{target}' lancé avec succès.",
        )
