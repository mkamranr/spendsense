"""Provider abstraction (spec §9.1). The categorization engine and insight service talk
to this interface only, so new providers never touch them."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


class LLMError(Exception):
    """A provider call failed. ``message`` is safe to show the user (never includes
    response bodies, which could echo data)."""

    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.message = message
        self.kind = kind  # connect | timeout | auth | not_found | tls | http | bad_output


@dataclass
class ProviderConfig:
    base_url: str
    model: str
    api_key: str | None = None
    temperature: float = 0.1
    max_tokens: int = 800
    timeout: float = 30.0
    retries: int = 1
    verify_tls: bool = True
    extra_headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ChatResult:
    data: dict
    latency_ms: int
    model: str


class LLMProvider(ABC):
    def __init__(self, config: ProviderConfig):
        self.config = config

    @abstractmethod
    def chat_json(self, system: str, user: str, *, max_tokens: int | None = None, expect_key: str | None = None) -> ChatResult:
        """Send one system + one user message; return the reply parsed as a JSON object."""

    @abstractmethod
    def list_models(self) -> list[str]:
        """Model identifiers the endpoint offers (may be empty if it can't list them)."""
