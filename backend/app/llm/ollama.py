"""Ollama speaks the OpenAI-compatible API under /v1; model listing falls back to its
native /api/tags endpoint for older versions."""

import httpx

from app.llm import openai_compatible
from app.llm.openai_compatible import OpenAICompatibleProvider


class OllamaProvider(OpenAICompatibleProvider):
    def list_models(self) -> list[str]:
        models = super().list_models()
        if models:
            return models
        root = self.config.base_url.rstrip("/").removesuffix("/v1")
        try:
            with httpx.Client(timeout=self.config.timeout, transport=openai_compatible.TRANSPORT, follow_redirects=False) as c:
                tags = c.get(f"{root}/api/tags").json().get("models", [])
        except (httpx.HTTPError, ValueError):
            return []
        return sorted({str(t.get("name")) for t in tags if isinstance(t, dict) and t.get("name")})
