"""Starting points for the AI Configuration form. No model is hard-coded (spec §9.2):
``model_hint`` is only placeholder text."""

PRESETS: dict[str, dict] = {
    "ollama": {"label": "Ollama", "type": "local", "base_url": "http://ollama:11434/v1", "needs_key": False,
               "model_hint": "e.g. qwen2.5:7b or llama3.1:8b — run `ollama pull <model>` first"},
    "vllm": {"label": "vLLM", "type": "local", "base_url": "http://vllm:8000/v1", "needs_key": False,
             "model_hint": "the model name vLLM was started with"},
    "lmstudio": {"label": "LM Studio", "type": "local", "base_url": "http://host.docker.internal:1234/v1", "needs_key": False,
                 "model_hint": "the model loaded in LM Studio"},
    "localai": {"label": "LocalAI", "type": "local", "base_url": "http://localai:8080/v1", "needs_key": False,
                "model_hint": "a model configured in LocalAI"},
    "openai": {"label": "OpenAI", "type": "cloud", "base_url": "https://api.openai.com/v1", "needs_key": True,
               "model_hint": "a chat model from your OpenAI account"},
    "openrouter": {"label": "OpenRouter", "type": "cloud", "base_url": "https://openrouter.ai/api/v1", "needs_key": True,
                   "model_hint": "provider/model, e.g. from openrouter.ai/models"},
    "custom": {"label": "Other OpenAI-compatible", "type": "local", "base_url": "", "needs_key": False,
               "model_hint": "model identifier"},
}

DEFAULT_CONFIG = {"temperature": 0.1, "max_tokens": 800, "timeout": 30, "retries": 1, "verify_tls": True}
