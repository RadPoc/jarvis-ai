"""
JARVIS — Quick Commands & Workflows Engine (V0.6)

Deterministic multi-step action sequences executed exclusively via the ActionRegistry.
Never invokes arbitrary shell commands.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import logging

from actions.base import ActionResult
from actions.registry import ActionRegistry

logger = logging.getLogger(__name__)


@dataclass
class WorkflowStep:
    action: str
    target: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    description: str = ""


@dataclass
class QuickCommand:
    id: str
    name: str
    description: str
    icon: str
    steps: List[WorkflowStep]


class WorkflowRegistry:
    """
    Manages predefined multi-step quick commands and executes them deterministically
    through the validated ActionRegistry.
    """

    def __init__(self, action_registry: ActionRegistry) -> None:
        self.action_registry = action_registry
        self._commands: Dict[str, QuickCommand] = {}
        self._register_default_workflows()

    def _register_default_workflows(self) -> None:
        # 1. Mode Jeu / Gaming Mode
        self.register(
            QuickCommand(
                id="gaming_mode",
                name="Mode Jeu",
                description="Ajuste le volume à 40% et lance Discord pour vos sessions de jeu.",
                icon="🎮",
                steps=[
                    WorkflowStep(
                        action="volume_set",
                        target="40",
                        params={"level": 40},
                        description="Volume ajusté à 40%",
                    ),
                    WorkflowStep(
                        action="open_app",
                        target="discord",
                        description="Lancement de Discord",
                    ),
                ],
            )
        )

        # 2. Mode Concentration / Focus Mode
        self.register(
            QuickCommand(
                id="focus_mode",
                name="Mode Concentration",
                description="Volume bas à 15% et ouverture du bloc-notes pour travailler au calme.",
                icon="🎯",
                steps=[
                    WorkflowStep(
                        action="volume_set",
                        target="15",
                        params={"level": 15},
                        description="Volume ajusté à 15%",
                    ),
                    WorkflowStep(
                        action="open_app",
                        target="notepad",
                        description="Ouverture du bloc-notes",
                    ),
                ],
            )
        )

        # 3. Mode Travail / Work Mode
        self.register(
            QuickCommand(
                id="work_mode",
                name="Mode Travail",
                description="Volume à 25% et ouverture du navigateur de recherche.",
                icon="💼",
                steps=[
                    WorkflowStep(
                        action="volume_set",
                        target="25",
                        params={"level": 25},
                        description="Volume ajusté à 25%",
                    ),
                    WorkflowStep(
                        action="browser_open",
                        target="https://www.google.com",
                        description="Ouverture du navigateur de travail",
                    ),
                ],
            )
        )

        # 4. Mode Musique / Music Mode
        self.register(
            QuickCommand(
                id="music_mode",
                name="Mode Musique",
                description="Volume à 50%, ouverture de Spotify et reprise de la lecture.",
                icon="🎵",
                steps=[
                    WorkflowStep(
                        action="volume_set",
                        target="50",
                        params={"level": 50},
                        description="Volume ajusté à 50%",
                    ),
                    WorkflowStep(
                        action="open_app",
                        target="spotify",
                        description="Ouverture de Spotify",
                    ),
                    WorkflowStep(
                        action="media_play_pause",
                        target="",
                        description="Reprise lecture média",
                    ),
                ],
            )
        )

        # 5. Bonne Nuit / Good Night
        self.register(
            QuickCommand(
                id="good_night",
                name="Bonne Nuit",
                description="Met en pause les médias, coupe le son et verrouille la session Windows.",
                icon="🌙",
                steps=[
                    WorkflowStep(
                        action="media_play_pause",
                        target="",
                        description="Pause de tous les médias",
                    ),
                    WorkflowStep(
                        action="volume_set",
                        target="0",
                        params={"level": 0},
                        description="Volume mis en sourdine",
                    ),
                    WorkflowStep(
                        action="system_lock",
                        target="",
                        description="Verrouillage de la session",
                    ),
                ],
            )
        )

    def register(self, command: QuickCommand) -> None:
        self._commands[command.id] = command

    def list_commands(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": cmd.id,
                "name": cmd.name,
                "description": cmd.description,
                "icon": cmd.icon,
                "steps_count": len(cmd.steps),
                "steps": [s.description or f"{s.action}:{s.target}" for s in cmd.steps],
            }
            for cmd in self._commands.values()
        ]

    def get_command(self, command_id: str) -> Optional[QuickCommand]:
        return self._commands.get(command_id)

    def execute(self, command_id: str) -> Dict[str, Any]:
        cmd = self.get_command(command_id)
        if not cmd:
            return {
                "success": False,
                "command_id": command_id,
                "message": f"Commande rapide '{command_id}' introuvable.",
                "steps_executed": [],
            }

        logger.info("Executing Quick Command: %s (%s)", cmd.name, cmd.id)
        executed_steps = []
        overall_success = True

        for step in cmd.steps:
            res: ActionResult = self.action_registry.dispatch(
                action_name=step.action,
                target=step.target,
                **step.params,
            )
            step_record = {
                "action": step.action,
                "target": step.target,
                "description": step.description,
                "success": res.success,
                "message": res.message,
                "error": res.error,
            }
            executed_steps.append(step_record)
            if not res.success:
                overall_success = False
                logger.warning("Quick Command step failed: %s -> %s", step.action, res.error)

        return {
            "success": overall_success,
            "command_id": cmd.id,
            "name": cmd.name,
            "message": (
                f"Workflow '{cmd.name}' exécuté avec succès."
                if overall_success
                else f"Workflow '{cmd.name}' partiellement complété."
            ),
            "steps_executed": executed_steps,
        }
