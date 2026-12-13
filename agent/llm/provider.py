"""
JARVIS — Concrete LLM Provider (V0.4)

Implements providers for:
  - Google Gemini REST API (with multimodal Vision, Google Search synthesis, conversation history)
  - OpenAI-compatible REST provider (OpenAI, Groq, OpenRouter, Ollama, etc.)
"""

import json
import logging
from typing import Any
import httpx

from agent.llm.base import BaseLLMProvider
from config.settings import (
    JARVIS_LLM_API_KEY,
    JARVIS_LLM_BASE_URL,
    JARVIS_LLM_MODEL,
    JARVIS_LLM_TIMEOUT,
)

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider(BaseLLMProvider):
    """
    Standard OpenAI-compatible chat completion provider.
    Works with OpenAI, Groq, OpenRouter, Ollama, LM Studio, etc.
    """

    def __init__(
        self,
        api_key: str,
        base_url: str = "",
        model: str = "",
        timeout: float = 12.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.timeout = timeout
        self.model = model.strip() or "gpt-4o-mini"

        # Resolve base_url
        if base_url.strip():
            self.base_url = base_url.strip().rstrip("/")
        elif self.api_key.startswith("gsk_"):
            self.base_url = "https://api.groq.com/openai/v1"
            if not model.strip():
                self.model = "llama-3.3-70b-versatile"
        else:
            self.base_url = "https://api.openai.com/v1"

    @property
    def provider_name(self) -> str:
        return "openai_compatible"

    def generate_plan(
        self,
        user_prompt: str,
        system_prompt: str,
        history: list[dict] | None = None,
    ) -> str:
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        if history:
            for h in history:
                role = "user" if h.get("role") == "user" else "assistant"
                messages.append({"role": role, "content": h.get("content", "")})
        messages.append({"role": "user", "content": user_prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
        }

        logger.info("Calling LLM provider at %s with model '%s'", self.base_url, self.model)

        with httpx.Client(timeout=self.timeout) as client:
            try:
                res = client.post(endpoint, headers=headers, json=payload)
                if res.status_code == 400 and "response_format" in res.text:
                    payload.pop("response_format", None)
                    res = client.post(endpoint, headers=headers, json=payload)

                res.raise_for_status()
                data = res.json()
                return data["choices"][0]["message"]["content"].strip()
            except Exception as exc:
                logger.error("OpenAI provider request failed: %s", exc)
                raise RuntimeError(f"LLM API call failed: {exc}") from exc

    def analyze_image(
        self,
        image_bytes_b64: str,
        prompt: str,
        system_prompt: str | None = None,
        history: list[dict] | None = None,
    ) -> str:
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        sys = system_prompt or "Tu es JARVIS. Analyse ce qui est affiché à l'écran et réponds en français de manière claire et concise."
        messages: list[dict[str, Any]] = [{"role": "system", "content": sys}]
        if history:
            for h in history:
                role = "user" if h.get("role") == "user" else "assistant"
                messages.append({"role": role, "content": h.get("content", "")})

        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{image_bytes_b64}"},
                },
            ],
        })

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }

        with httpx.Client(timeout=self.timeout) as client:
            res = client.post(endpoint, headers=headers, json=payload)
            res.raise_for_status()
            data = res.json()
            return data["choices"][0]["message"]["content"].strip()

    def synthesize_search(
        self,
        query: str,
        search_results: list[dict],
        history: list[dict] | None = None,
    ) -> str:
        snippets_text = "\n\n".join(
            f"Source {i+1} : {r.get('title')} ({r.get('url')})\n{r.get('snippet')}"
            for i, r in enumerate(search_results)
        )
        user_prompt = (
            f"Question de l'utilisateur : « {query} »\n\n"
            f"Résultats de recherche web récents :\n{snippets_text}\n\n"
            "Synthétise une réponse naturelle, précise et concise en français. "
            "Cite la ou les sources pertinentes."
        )
        return self.generate_plan(
            user_prompt=user_prompt,
            system_prompt="Tu es JARVIS, assistant IA personnel. Réponds de façon concise, naturelle et fluide en français.",
            history=history,
        )


class GeminiProvider(BaseLLMProvider):
    """
    Direct Google Gemini REST API provider using generateContent.
    Docs: https://ai.google.dev/api/rest
    Supports multimodal screen vision analysis, search synthesis, and conversation history.
    """

    def __init__(
        self,
        api_key: str,
        model: str = "",
        timeout: float = 12.0,
    ) -> None:
        self.api_key = api_key.strip()
        self.timeout = timeout
        # Primary verified models
        self.model = model.strip() or "gemini-3.6-flash"

    @property
    def provider_name(self) -> str:
        return f"gemini ({self.model})"

    def _call_gemini(self, payload: dict, is_json_response: bool = False) -> str:
        """Helper to invoke Gemini API with automatic fallback models."""
        models_to_try = [self.model]
        for fallback in ("gemini-flash-lite-latest", "gemini-3.6-flash", "gemini-2.5-flash"):
            if fallback not in models_to_try:
                models_to_try.append(fallback)

        with httpx.Client(timeout=self.timeout) as client:
            last_err = None
            for model_name in models_to_try:
                endpoint = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                    f"?key={self.api_key}"
                )
                try:
                    logger.info("Calling Google Gemini provider with model '%s'", model_name)
                    res = client.post(endpoint, json=payload)
                    if res.status_code in (429, 503, 404):
                        logger.warning(
                            "Gemini model '%s' returned %d; trying next available model...",
                            model_name, res.status_code,
                        )
                        last_err = f"{res.status_code} {res.text[:100]}"
                        continue

                    res.raise_for_status()
                    data = res.json()
                    candidates = data.get("candidates", [])
                    if not candidates:
                        raise RuntimeError("Gemini returned no candidates (blocked or empty)")

                    parts = candidates[0].get("content", {}).get("parts", [])
                    text_parts = [p["text"] for p in parts if "text" in p]
                    if not text_parts:
                        raise RuntimeError("Gemini returned parts without text")

                    return "".join(text_parts).strip()

                except Exception as exc:
                    logger.warning("Gemini attempt with '%s' failed: %s", model_name, exc)
                    last_err = exc

            raise RuntimeError(f"All Gemini models failed. Last error: {last_err}")

    def generate_plan(
        self,
        user_prompt: str,
        system_prompt: str,
        history: list[dict] | None = None,
    ) -> str:
        contents: list[dict] = []
        if history:
            for h in history:
                role = "user" if h.get("role") == "user" else "model"
                contents.append({
                    "role": role,
                    "parts": [{"text": h.get("content", "")}],
                })

        contents.append({
            "role": "user",
            "parts": [{"text": user_prompt}],
        })

        payload = {
            "systemInstruction": {
                "parts": [{"text": system_prompt}]
            },
            "contents": contents,
            "generationConfig": {
                "temperature": 0.0,
                "responseMimeType": "application/json",
            },
        }
        return self._call_gemini(payload, is_json_response=True)

    def analyze_image(
        self,
        image_bytes_b64: str,
        prompt: str,
        system_prompt: str | None = None,
        history: list[dict] | None = None,
    ) -> str:
        sys_inst = system_prompt or (
            "Tu es JARVIS, assistant IA pour PC Windows. "
            "Analyse l'écran de l'utilisateur avec précision et concision en français. "
            "Réponds directement à sa question sans phrases inutiles."
        )

        contents: list[dict] = []
        if history:
            for h in history:
                role = "user" if h.get("role") == "user" else "model"
                contents.append({
                    "role": role,
                    "parts": [{"text": h.get("content", "")}],
                })

        # Multimodal user turn with inline JPEG image and text prompt
        contents.append({
            "role": "user",
            "parts": [
                {
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": image_bytes_b64,
                    }
                },
                {
                    "text": prompt or "Décris ce qui est affiché sur cet écran."
                },
            ],
        })

        payload = {
            "systemInstruction": {
                "parts": [{"text": sys_inst}]
            },
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 300,
            },
        }
        return self._call_gemini(payload, is_json_response=False)

    def synthesize_search(
        self,
        query: str,
        search_results: list[dict],
        history: list[dict] | None = None,
    ) -> str:
        if not search_results:
            return f"Je n'ai trouvé aucun résultat récent sur internet concernant « {query} »."

        sources_lines = []
        for i, r in enumerate(search_results[:5], 1):
            title = r.get("title", "Sans titre")
            snippet = r.get("snippet", "")
            url = r.get("url", "")
            sources_lines.append(f"[{i}] {title}\nExtrait: {snippet}\nLien: {url}")

        sources_context = "\n\n".join(sources_lines)
        user_prompt = (
            f"Question de l'utilisateur : « {query} »\n\n"
            f"Résultats de recherche web récents :\n{sources_context}\n\n"
            "Synthétise une réponse naturelle, précise et concise en français (2 à 4 phrases max). "
            "Donne l'information essentielle et cite la ou les sources principales."
        )

        contents: list[dict] = []
        if history:
            for h in history:
                role = "user" if h.get("role") == "user" else "model"
                contents.append({
                    "role": role,
                    "parts": [{"text": h.get("content", "")}],
                })

        contents.append({
            "role": "user",
            "parts": [{"text": user_prompt}],
        })

        payload = {
            "systemInstruction": {
                "parts": [{
                    "text": "Tu es JARVIS, assistant IA personnel. Réponds de manière fluide, exacte et polie en français."
                }]
            },
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 250,
            },
        }
        return self._call_gemini(payload, is_json_response=False)


def get_llm_provider() -> BaseLLMProvider | None:
    """
    Factory that returns the configured LLM provider instance.
    Returns None if JARVIS_LLM_API_KEY is not set.

    Auto-detects:
      - Google Gemini (keys starting with AIza or AQ., or model/base_url with 'gemini')
      - Groq (keys starting with gsk_)
      - OpenAI / Generic OpenAI-compatible
    """
    if not JARVIS_LLM_API_KEY:
        logger.info("JARVIS_LLM_API_KEY is not set — AI Planner will use deterministic fallback.")
        return None

    # Auto-detect Google Gemini
    is_gemini = (
        JARVIS_LLM_API_KEY.startswith("AIza")
        or JARVIS_LLM_API_KEY.startswith("AQ.")
        or "gemini" in JARVIS_LLM_MODEL.lower()
        or "googleapis" in JARVIS_LLM_BASE_URL.lower()
    )

    if is_gemini and not JARVIS_LLM_BASE_URL.strip():
        model = JARVIS_LLM_MODEL.strip() or "gemini-3.6-flash"
        logger.info("Detected Gemini configuration. Using native GeminiProvider (%s).", model)
        return GeminiProvider(
            api_key=JARVIS_LLM_API_KEY,
            model=model,
            timeout=JARVIS_LLM_TIMEOUT,
        )

    return OpenAICompatibleProvider(
        api_key=JARVIS_LLM_API_KEY,
        base_url=JARVIS_LLM_BASE_URL,
        model=JARVIS_LLM_MODEL,
        timeout=JARVIS_LLM_TIMEOUT,
    )
