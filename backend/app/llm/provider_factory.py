from app.core.encryption import decrypt_secret
from app.llm.base import LLMProvider, ProviderConfig
from app.llm.ollama import OllamaProvider
from app.llm.openai_compatible import OpenAICompatibleProvider
from app.llm.presets import DEFAULT_CONFIG
from app.models import AIProvider


def build(row: AIProvider) -> LLMProvider:
    cfg = {**DEFAULT_CONFIG, **(row.configuration_json or {})}
    extra = {}
    if row.preset == "openrouter":  # OpenRouter asks apps to identify themselves
        extra = {"X-Title": "SpendSense"}
    config = ProviderConfig(
        base_url=row.base_url,
        model=row.model_name,
        api_key=decrypt_secret(row.encrypted_api_key) if row.encrypted_api_key else None,
        temperature=float(cfg["temperature"]),
        max_tokens=int(cfg["max_tokens"]),
        timeout=float(cfg["timeout"]),
        retries=int(cfg["retries"]),
        verify_tls=bool(cfg["verify_tls"]),
        extra_headers=extra,
    )
    return (OllamaProvider if row.preset == "ollama" else OpenAICompatibleProvider)(config)
