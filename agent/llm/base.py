"""
JARVIS — Base LLM Provider (V0.4)

Defines the interface for any LLM provider used by the AI Planner,
including conversational planning, multimodal screen vision analysis,
and web search synthesis.
"""

from abc import ABC, abstractmethod


class BaseLLMProvider(ABC):
    """
    Abstract interface for LLM providers.
    Decouples the AI Planner from specific LLM vendors (Google Gemini, OpenAI, Groq, etc.).
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Name of the provider (e.g. 'gemini (gemini-flash-lite-latest)')."""
        ...

    @abstractmethod
    def generate_plan(
        self,
        user_prompt: str,
        system_prompt: str,
        history: list[dict] | None = None,
    ) -> str:
        """
        Send user prompt, system prompt, and optional conversation history to LLM
        and return the raw text/JSON response.
        """
        ...

    def analyze_image(
        self,
        image_bytes_b64: str,
        prompt: str,
        system_prompt: str | None = None,
        history: list[dict] | None = None,
    ) -> str:
        """
        Send base64-encoded JPEG image and instruction to a multimodal vision model.
        Default raises NotImplementedError if the provider does not support vision.
        """
        raise NotImplementedError(f"Multimodal vision is not supported by {self.provider_name}")

    def synthesize_search(
        self,
        query: str,
        search_results: list[dict],
        history: list[dict] | None = None,
    ) -> str:
        """
        Synthesize web search results into a concise French response.
        Default raises NotImplementedError if the provider does not support synthesis.
        """
        raise NotImplementedError(f"Search synthesis is not supported by {self.provider_name}")
