"""
JARVIS — AI Planner & Execution Engine (V0.4)

Supports 4 distinct operational modes:
  1. response        — Conversational QA, calculations, explanations (NO Windows action)
  2. web_search      — Live internet research via agent/web/search.py + Gemini synthesis
  3. screen_analysis — Local Windows screen capture + Gemini Vision multimodal analysis
  4. action          — Windows desktop actions via ActionRegistry (Spotify, Volume, Apps, Lock, Sleep)

Guarantees:
  - Strict Pydantic validation on all actions
  - Short-term conversational memory context
  - Deterministic fallback when LLM is unavailable
  - Absolute security: zero arbitrary shell or script execution
"""

import inspect
import json
import logging
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator

from actions.base import ActionResult
from actions.browser import is_safe_url
from actions.registry import ActionRegistry
from agent.llm.base import BaseLLMProvider
from agent.llm.provider import get_llm_provider
from agent.memory import ConversationMemory
from agent.screen.capture import capture_screen_jpeg_base64
from agent.web.search import search_web
from config.settings import APP_ALLOWLIST
from intent.mapper import map_intent, strip_wake_word

logger = logging.getLogger(__name__)

ALLOWED_ACTIONS = {
    "open_app",
    "spotify_search",
    "spotify_play",
    "media_play_pause",
    "media_next",
    "media_previous",
    "volume_set",
    "volume_up",
    "volume_down",
    "browser_open",
    "browser_search",
    "youtube_search",
    "system_lock",
    "system_sleep",
}


# ===========================================================================
# Pydantic ActionPlan & Intent Schemas
# ===========================================================================


class ActionItem(BaseModel):
    """Represents a single validated action in an ActionPlan."""
    action: str
    target: str | None = None
    query: str | None = None
    song: str | None = None
    artist: str | None = None
    url: str | None = None
    level: int | None = None
    step: int | None = None

    @field_validator("action", mode="before")
    @classmethod
    def validate_action_name(cls, v: str) -> str:
        name = str(v).strip().lower()
        if name not in ALLOWED_ACTIONS:
            raise ValueError(
                f"Action inconnue ou non autorisée: '{name}'. "
                f"Actions autorisées: {sorted(ALLOWED_ACTIONS)}"
            )
        return name

    @model_validator(mode="after")
    def validate_action_parameters(self) -> "ActionItem":
        # 1. open_app validation
        if self.action == "open_app":
            if not self.target or not self.target.strip():
                raise ValueError("L'action 'open_app' requiert un paramètre 'target'.")
            t = self.target.strip().lower()
            if t not in APP_ALLOWLIST:
                raise ValueError(
                    f"Cible non autorisée pour open_app: '{t}'. "
                    f"Applications autorisées: {sorted(APP_ALLOWLIST.keys())}"
                )
            self.target = t

        # 2. Search actions validation
        elif self.action in ("spotify_search", "browser_search", "youtube_search"):
            q = (self.query or self.target or "").strip()
            if not q:
                raise ValueError(f"L'action '{self.action}' requiert une requête de recherche ('query').")
            self.query = q

        # 3. Spotify play validation
        elif self.action == "spotify_play":
            s = (self.song or self.target or "").strip()
            if not s:
                raise ValueError("L'action 'spotify_play' requiert le titre du morceau ('song').")
            self.song = s
            if self.artist:
                self.artist = self.artist.strip()

        # 4. Volume set validation
        elif self.action == "volume_set":
            if self.level is None:
                if self.target and self.target.isdigit():
                    self.level = int(self.target)
                else:
                    raise ValueError("L'action 'volume_set' requiert un niveau ('level') entre 0 et 100.")
            if not (0 <= self.level <= 100):
                raise ValueError(f"Niveau de volume hors limites (0-100): {self.level}")

        # 5. Volume up / down validation
        elif self.action in ("volume_up", "volume_down"):
            if self.step is None:
                self.step = 5
            elif not (1 <= self.step <= 50):
                raise ValueError(f"Pas de volume invalide (1-50): {self.step}")

        # 6. Browser open validation
        elif self.action == "browser_open":
            u = (self.url or self.target or "").strip()
            if not is_safe_url(u):
                raise ValueError(f"URL non sécurisée ou invalide pour browser_open: '{u}'")
            self.url = u

        return self

    def to_dispatch_params(self) -> dict[str, Any]:
        """Convert ActionItem fields to kwargs for ActionRegistry.dispatch()."""
        params: dict[str, Any] = {}
        if self.query is not None:
            params["query"] = self.query
        if self.song is not None:
            params["song"] = self.song
        if self.artist is not None:
            params["artist"] = self.artist
        if self.url is not None:
            params["url"] = self.url
        if self.level is not None:
            params["level"] = self.level
        if self.step is not None:
            params["step"] = self.step
        return params


class ActionPlan(BaseModel):
    """Sequential list of validated actions generated by AI Planner."""
    actions: list[ActionItem] = Field(min_length=1, max_length=10)


class PlannerIntent(BaseModel):
    """
    Categorized user intent in V0.4:
      - response: direct verbal answer without OS modification
      - web_search: live online query
      - screen_analysis: capture and analyze local display
      - action: Windows desktop controls
    """
    type: Literal["response", "web_search", "screen_analysis", "action"]
    response: str | None = None
    query: str | None = None
    instruction: str | None = None
    actions: list[ActionItem] | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_intent(cls, data: Any) -> Any:
        if isinstance(data, dict):
            # If payload is legacy {"actions": [...]}, treat as action
            if "type" not in data and "actions" in data:
                data["type"] = "action"
            # If payload is {"response": "..."}, treat as response
            elif "type" not in data and "response" in data:
                data["type"] = "response"
        return data


class PlanExecutionResult(BaseModel):
    """Detailed summary of the plan/intent execution."""
    success: bool
    transcript: str
    message: str
    type: str = "action"  # response | action | web_search | screen_analysis
    error: str | None = None
    actions_executed: list[dict[str, Any]] = Field(default_factory=list)
    fallback_used: bool = False
    first_action: str | None = None
    first_target: str | None = None
    sources: list[dict[str, str]] | None = None
    screenshot_analyzed: bool = False


# ===========================================================================
# AI Planner System Prompt
# ===========================================================================

PLANNER_SYSTEM_PROMPT = """Tu es JARVIS, l'assistant IA personnel et sécurisé pour PC Windows.
Ton rôle est d'analyser la requête utilisateur (en français ou anglais) et de classifier la demande dans STRICTEMENT l'une des 4 intentions suivantes au format JSON :

1. RÉPONSE DIRECTE / QUESTION GÉNÉRALE (sans action Windows) :
   Si l'utilisateur pose une question de culture, demande un calcul, une blague, une explication, ou discute :
   {"type": "response", "response": "<ta réponse directe, concise, fluide et polie en français>"}
   Exemples :
   - "c'est quoi la capitale du Japon ?" -> {"type": "response", "response": "La capitale du Japon est Tokyo."}
   - "qui a inventé le téléphone ?" -> {"type": "response", "response": "Le téléphone a été inventé par Alexander Graham Bell et Antonio Meucci."}
   - "combien font 27 fois 43 ?" -> {"type": "response", "response": "27 fois 43 font 1161."}
   - "raconte-moi une blague" -> {"type": "response", "response": "Pourquoi les plongeurs plongent-ils toujours en arrière ? Parce que sinon ils tombent dans le bateau."}
   - "qui est Elon Musk ?" -> {"type": "response", "response": "Elon Musk est un entrepreneur et ingénieur à la tête de Tesla, SpaceX et xAI."}
   - "merci Jarvis" -> {"type": "response", "response": "À votre service, Monsieur."}

2. RECHERCHE WEB EN TEMPS RÉEL :
   Si l'utilisateur demande une information d'actualité récente, une météo, un résultat sportif ou un prix sur Internet :
   {"type": "web_search", "query": "<requête de recherche claire>"}
   Exemples :
   - "cherche qui a gagné le match d'hier" -> {"type": "web_search", "query": "resultats match football hier"}
   - "quelle est la météo demain à Casablanca ?" -> {"type": "web_search", "query": "meteo Casablanca demain"}
   - "cherche les dernières nouvelles sur NVIDIA" -> {"type": "web_search", "query": "dernieres nouvelles NVIDIA"}
   - "trouve-moi le prix actuel de la PS5" -> {"type": "web_search", "query": "prix PS5 actuel"}
   - "cherche la dernière vidéo de Mastu sur YouTube" -> {"type": "web_search", "query": "derniere video YouTube Mastu"}

3. ANALYSE DE L'ÉCRAN WINDOWS :
   Si l'utilisateur demande explicitement de regarder ou analyser ce qui est affiché sur son écran :
   {"type": "screen_analysis", "instruction": "<consigne d'analyse>"}
   (Si l'utilisateur demande AUSSI d'ouvrir une application après avoir regardé, ajoute "actions": [...])
   Exemples :
   - "regarde mon écran" -> {"type": "screen_analysis", "instruction": "Décris ce qui est affiché sur mon écran."}
   - "qu'est-ce qu'il y a sur mon écran ?" -> {"type": "screen_analysis", "instruction": "Explique ce qui est visible à l'écran."}
   - "regarde cette erreur et dis-moi ce qui ne va pas" -> {"type": "screen_analysis", "instruction": "Analyse l'erreur affichée et explique comment la résoudre."}
   - "regarde mon écran et ouvre Chrome" -> {"type": "screen_analysis", "instruction": "Regarde l'écran", "actions": [{"action": "open_app", "target": "chrome"}]}

4. ACTIONS WINDOWS DU SYSTÈME :
   Si l'utilisateur demande d'effectuer une action sur le PC (lancer une application, musique, volume, veille, verrouillage) :
   {"type": "action", "actions": [{"action": "...", ...}]}
   ACTIONS AUTORISÉES :
   - open_app (target: spotify, chrome, edge, notepad, calculator, opera)
   - spotify_search (query)
   - spotify_play (song, artist optionnel)
   - media_play_pause, media_next, media_previous
   - volume_set (level: 0-100), volume_up (step: 1-50), volume_down (step: 1-50)
   - browser_open (url), browser_search (query), youtube_search (query)
   - system_lock, system_sleep
   Exemples :
   - "ouvre Spotify" -> {"type": "action", "actions": [{"action": "open_app", "target": "spotify"}]}
   - "monte le volume" -> {"type": "action", "actions": [{"action": "volume_up", "step": 5}]}
   - "verrouille le PC" -> {"type": "action", "actions": [{"action": "system_lock"}]}
   - "mets le PC en veille" -> {"type": "action", "actions": [{"action": "system_sleep"}]}

RÈGLES CRITIQUES :
- Réponds UNIQUEMENT avec un objet JSON.
- N'inclus JAMAIS de code bash, shell, cmd ou PowerShell.
- Ne transforme JAMAIS une simple question en action Windows.
"""


_DEFAULT_PROVIDER = object()


class AIPlanner:
    """
    Coordinates V0.4 Conversational QA, Web Research, Screen Vision,
    Pydantic validation, ActionRegistry execution, and conversation memory.
    """

    def __init__(
        self,
        registry: ActionRegistry,
        provider: Any = _DEFAULT_PROVIDER,
        memory: ConversationMemory | None = None,
    ) -> None:
        self.registry = registry
        self.provider: BaseLLMProvider | None = (
            get_llm_provider() if provider is _DEFAULT_PROVIDER else provider
        )
        self.memory: ConversationMemory = memory if memory is not None else ConversationMemory(max_turns=8)

    def _call_provider_plan(self, prompt: str) -> str:
        """Call provider with optional history support."""
        if self.provider is None:
            raise RuntimeError("Aucun provider LLM configuré (JARVIS_LLM_API_KEY absent).")

        sig = inspect.signature(self.provider.generate_plan)
        if "history" in sig.parameters:
            return self.provider.generate_plan(
                prompt,
                PLANNER_SYSTEM_PROMPT,
                history=self.memory.get_history(),
            )
        return self.provider.generate_plan(prompt, PLANNER_SYSTEM_PROMPT)

    def plan_intent_with_llm(self, transcript: str) -> PlannerIntent:
        """Ask LLM to classify and plan the transcript into a typed PlannerIntent."""
        raw_output = self._call_provider_plan(transcript)
        logger.info("Raw LLM output: %s", raw_output)

        try:
            parsed = json.loads(raw_output)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Réponse LLM non-JSON: {raw_output}") from exc

        return PlannerIntent.model_validate(parsed)

    def plan_with_llm(self, transcript: str) -> ActionPlan:
        """
        Backwards-compatible method for legacy V0.3 tests expecting an ActionPlan.
        Raises ValueError if LLM returned a non-action intent or disallowed action.
        """
        intent = self.plan_intent_with_llm(transcript)
        if intent.type == "action" and intent.actions:
            return ActionPlan(actions=intent.actions)
        raise ValueError(f"L'intention retournée n'est pas une action Windows : type={intent.type}")

    def plan_intent(self, transcript: str) -> tuple[PlannerIntent | None, bool]:
        """
        Produce a PlannerIntent for transcript.
        Tries LLM first; if LLM fails, falls back to deterministic keyword mapper.
        Returns (intent, fallback_used).
        """
        clean_text = strip_wake_word(transcript).strip()
        if not clean_text:
            return None, False

        # 1. Try LLM
        if self.provider is not None:
            try:
                intent = self.plan_intent_with_llm(clean_text)
                logger.info("LLM planning successful: type='%s'", intent.type)
                return intent, False
            except Exception as exc:
                logger.warning("LLM planning failed (%s); checking deterministic fallback.", exc)

        # 2. Deterministic Fallback (V0.2/V0.3 actions)
        mapped = map_intent(transcript)
        if mapped is not None:
            logger.info("Deterministic fallback matched: action='%s' target='%s'", mapped.action, mapped.target)
            intent = PlannerIntent(
                type="action",
                actions=[ActionItem(action=mapped.action, target=mapped.target)],
            )
            return intent, True

        return None, False

    def plan(self, transcript: str) -> tuple[ActionPlan | None, bool]:
        """
        Backwards-compatible method for tests expecting (ActionPlan, fallback_used).
        """
        intent, fallback_used = self.plan_intent(transcript)
        if intent is not None and intent.type == "action" and intent.actions:
            return ActionPlan(actions=intent.actions), fallback_used
        return None, fallback_used

    def execute_plan(
        self,
        plan: ActionPlan,
        transcript: str,
        fallback_used: bool = False,
    ) -> PlanExecutionResult:
        """
        Sequentially execute each action in the plan via ActionRegistry.
        Halt execution immediately if any action fails.
        """
        executed_records: list[dict[str, Any]] = []
        messages: list[str] = []
        first_action: str | None = None
        first_target: str | None = None

        overall_success = True
        overall_error: str | None = None

        for idx, item in enumerate(plan.actions):
            if idx == 0:
                first_action = item.action
                first_target = item.target or item.song or item.query or (str(item.level) if item.level is not None else None)

            dispatch_target = item.target or ""
            dispatch_params = item.to_dispatch_params()

            logger.info(
                "Executing plan step %d/%d: action='%s' target='%s' params=%s",
                idx + 1, len(plan.actions), item.action, dispatch_target, dispatch_params,
            )

            res: ActionResult = self.registry.dispatch(
                item.action,
                target=dispatch_target,
                **dispatch_params,
            )

            record = {
                "action": item.action,
                "target": dispatch_target,
                "params": dispatch_params,
                "success": res.success,
                "message": res.message,
                "error": res.error,
            }
            executed_records.append(record)

            if res.success:
                if res.message:
                    messages.append(res.message)
            else:
                overall_success = False
                overall_error = res.error or f"Échec de l'action '{item.action}'."
                logger.warning(
                    "Step %d (%s) failed: %s — halting remaining actions.",
                    idx + 1, item.action, overall_error,
                )
                break

        combined_message = " ".join(messages) if messages else (overall_error or "Aucune action exécutée.")

        return PlanExecutionResult(
            success=overall_success,
            transcript=transcript,
            message=combined_message,
            type="action",
            error=overall_error,
            actions_executed=executed_records,
            fallback_used=fallback_used,
            first_action=first_action,
            first_target=first_target,
        )

    def plan_and_execute(self, transcript: str) -> PlanExecutionResult:
        """
        High-level orchestrator:
          1. Determines intent (response, web_search, screen_analysis, action).
          2. Dispatches to the appropriate subsystem.
          3. Updates conversation memory.
          4. Returns structured PlanExecutionResult.
        """
        intent, fallback_used = self.plan_intent(transcript)

        if intent is None:
            return PlanExecutionResult(
                success=False,
                transcript=transcript,
                message="Commande ou question non reconnue. Vous pouvez me poser une question, me demander de chercher sur le web, d'analyser votre écran ou de contrôler le PC.",
                type="response",
                error="no_intent_match",
                fallback_used=fallback_used,
            )

        # ------------------------------------------------------------------
        # 1. Direct Conversational Response
        # ------------------------------------------------------------------
        if intent.type == "response":
            resp_text = intent.response or "Je suis à votre écoute."
            self.memory.add_user_message(transcript)
            self.memory.add_assistant_message(resp_text)
            return PlanExecutionResult(
                success=True,
                transcript=transcript,
                message=resp_text,
                type="response",
                fallback_used=fallback_used,
            )

        # ------------------------------------------------------------------
        # 2. Live Web Search & Synthesis
        # ------------------------------------------------------------------
        if intent.type == "web_search":
            query = (intent.query or transcript).strip()
            logger.info("Executing web search pipeline for: '%s'", query)

            search_results = search_web(query, max_results=5)
            if self.provider is not None:
                try:
                    answer = self.provider.synthesize_search(
                        query, search_results, history=self.memory.get_history()
                    )
                except Exception as exc:
                    logger.warning("Search synthesis via LLM failed: %s", exc)
                    if search_results:
                        answer = f"D'après mes recherches sur le web pour « {query} » : {search_results[0].get('snippet', '')}"
                    else:
                        answer = f"Je n'ai pas pu récupérer de résultats web pour « {query} »."
            else:
                if search_results:
                    answer = f"Résultat pour « {query} » : {search_results[0].get('snippet', '')}"
                else:
                    answer = f"Recherche web indisponible pour « {query} »."

            self.memory.add_user_message(transcript)
            self.memory.add_assistant_message(answer)

            return PlanExecutionResult(
                success=True,
                transcript=transcript,
                message=answer,
                type="web_search",
                sources=search_results,
                fallback_used=fallback_used,
            )

        # ------------------------------------------------------------------
        # 3. Local Screen Capture & Vision Analysis
        # ------------------------------------------------------------------
        if intent.type == "screen_analysis":
            instruction = (intent.instruction or "Décris ce qui est affiché à l'écran.").strip()
            logger.info("Executing screen analysis with instruction: '%s'", instruction)

            b64_image, dims = capture_screen_jpeg_base64()
            if not b64_image or self.provider is None:
                err_msg = "Impossible de capturer ou d'analyser l'écran actuellement."
                return PlanExecutionResult(
                    success=False,
                    transcript=transcript,
                    message=err_msg,
                    type="screen_analysis",
                    error="screen_analysis_failed",
                    fallback_used=fallback_used,
                )

            try:
                analysis = self.provider.analyze_image(
                    b64_image,
                    instruction,
                    history=self.memory.get_history(),
                )
            except Exception as exc:
                logger.error("Vision analysis failed: %s", exc)
                return PlanExecutionResult(
                    success=False,
                    transcript=transcript,
                    message="Une erreur est survenue lors de l'analyse visuelle de l'écran.",
                    type="screen_analysis",
                    error=str(exc),
                    fallback_used=fallback_used,
                )

            # Check if chained actions were also requested
            actions_executed = []
            if intent.actions:
                action_plan = ActionPlan(actions=intent.actions)
                act_res = self.execute_plan(action_plan, transcript, fallback_used)
                actions_executed = act_res.actions_executed
                if act_res.message:
                    analysis = f"{analysis} {act_res.message}"

            self.memory.add_user_message(transcript)
            self.memory.add_assistant_message(analysis)

            return PlanExecutionResult(
                success=True,
                transcript=transcript,
                message=analysis,
                type="screen_analysis",
                screenshot_analyzed=True,
                actions_executed=actions_executed,
                fallback_used=fallback_used,
            )

        # ------------------------------------------------------------------
        # 4. Windows Desktop Action
        # ------------------------------------------------------------------
        if intent.type == "action" and intent.actions:
            action_plan = ActionPlan(actions=intent.actions)
            result = self.execute_plan(action_plan, transcript, fallback_used=fallback_used)
            self.memory.add_user_message(transcript)
            self.memory.add_assistant_message(result.message)
            return result

        return PlanExecutionResult(
            success=False,
            transcript=transcript,
            message="Directive non exécutable.",
            error="invalid_intent",
            fallback_used=fallback_used,
        )
