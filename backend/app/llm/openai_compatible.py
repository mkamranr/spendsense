"""Client for any OpenAI-compatible chat-completions API: Ollama, vLLM, LM Studio,
LocalAI, OpenAI, OpenRouter and others. No tools/functions are ever offered to the model."""

import json
import re
import time
from urllib.parse import urlsplit

import httpx

from app.llm.base import ChatResult, LLMError, LLMProvider

# Tests swap in an httpx.MockTransport here; production uses the real network.
TRANSPORT: httpx.BaseTransport | None = None

_FENCE = re.compile(r"```(?:json)?", re.I)
# Reasoning models (DeepSeek R1, Qwen, ...) may think out loud before answering.
_THINK = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.I | re.S)
_TRUNCATED = "The model's reply was cut off before it finished. Raise “Max tokens” in LLM Settings, or choose a non-reasoning model."


def extract_json(text: str, expect_key: str | None = None) -> dict:
    """The JSON object in a model's reply, wherever it is: reasoning blocks, code fences and
    prose around it are ignored. With ``expect_key``, the first object holding that key wins."""
    text = _THINK.sub("", text or "")
    if re.search(r"<(think|thinking|reasoning)>", text, re.I):  # reasoning never finished
        raise LLMError(_TRUNCATED, "truncated")
    text = _FENCE.sub("", text).strip()
    try:
        value = json.loads(text)
        if isinstance(value, dict) and (expect_key is None or expect_key in value):
            return value
    except json.JSONDecodeError:
        pass
    decoder, fallback = json.JSONDecoder(), None
    for m in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            if expect_key is None or expect_key in value:
                return value
            fallback = fallback or value
    if fallback is not None and expect_key is None:
        return fallback
    if fallback is not None:  # e.g. one item of a reply that was cut off mid-list
        raise LLMError(f"The model's JSON didn't contain “{expect_key}”.", "bad_output")
    if "{" not in text:
        raise LLMError("The model didn't return JSON.", "bad_output")
    raise LLMError("The model returned malformed JSON.", "bad_output")


class OpenAICompatibleProvider(LLMProvider):
    def _client(self) -> httpx.Client:
        headers = {"Content-Type": "application/json", **self.config.extra_headers}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return httpx.Client(
            base_url=self.config.base_url.rstrip("/") + "/",
            headers=headers,
            timeout=httpx.Timeout(self.config.timeout, connect=min(10.0, self.config.timeout)),
            verify=self.config.verify_tls,
            follow_redirects=False,  # a redirect could carry the key to another host
            transport=TRANSPORT,
        )

    def _request(self, method: str, path: str, payload: dict | None = None) -> httpx.Response:
        host = urlsplit(self.config.base_url).hostname
        attempts = max(1, self.config.retries + 1)
        last: LLMError | None = None
        for attempt in range(attempts):
            try:
                with self._client() as client:
                    resp = client.request(method, path, json=payload)
            except httpx.ConnectError as exc:
                if "certificate" in str(exc).lower() or "ssl" in str(exc).lower():
                    raise LLMError("The provider's TLS certificate couldn't be verified.", "tls") from exc
                last = LLMError(f"Couldn't connect to {host}. Is the server running and reachable from SpendSense?", "connect")
            except httpx.TimeoutException:
                last = LLMError(f"No reply from {host} within {self.config.timeout:g} seconds.", "timeout")
            except httpx.HTTPError as exc:
                last = LLMError(f"Request to {host} failed ({type(exc).__name__}).", "connect")
            else:
                if resp.status_code in (401, 403):
                    raise LLMError("The provider rejected the API key.", "auth")
                if resp.status_code == 404:
                    raise LLMError("Not found: check the base URL (usually ends in /v1) and the model name.", "not_found")
                if resp.status_code in (429, 500, 502, 503, 504):
                    last = LLMError(f"The provider is busy or failing (HTTP {resp.status_code}).", "http")
                elif resp.status_code >= 400:
                    raise LLMError(f"The provider returned HTTP {resp.status_code}.", "http")
                else:
                    return resp
            if attempt + 1 < attempts:
                time.sleep(min(4.0, 0.5 * 2**attempt))
        assert last is not None
        raise last

    def chat_json(self, system: str, user: str, *, max_tokens: int | None = None, expect_key: str | None = None) -> ChatResult:
        payload = {
            "model": self.config.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.config.temperature,
            "max_tokens": max(self.config.max_tokens, max_tokens or 0),
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        started = time.perf_counter()
        try:
            resp = self._request("POST", "chat/completions", payload)
        except LLMError as exc:
            # Some servers don't support response_format; retry once without it.
            if exc.kind != "http" or "400" not in exc.message:
                raise
            payload.pop("response_format")
            resp = self._request("POST", "chat/completions", payload)
        latency = int((time.perf_counter() - started) * 1000)
        try:
            body = resp.json()
            choice = body["choices"][0]
            content = choice["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LLMError("The provider's reply wasn't in the chat-completions format.", "bad_output") from exc
        try:
            data = extract_json(content, expect_key)
        except LLMError as exc:
            # A reply that hit the token limit is cut off mid-JSON: say so rather than "malformed".
            if choice.get("finish_reason") == "length" or (not content.strip() and choice["message"].get("reasoning")):
                raise LLMError(_TRUNCATED, "truncated") from exc
            raise
        return ChatResult(data=data, latency_ms=latency, model=str(body.get("model") or self.config.model))

    def list_models(self) -> list[str]:
        try:
            body = self._request("GET", "models").json()
        except (LLMError, ValueError):
            return []
        items = body.get("data") or body.get("models") or []
        names = [str(m.get("id") or m.get("name")) for m in items if isinstance(m, dict) and (m.get("id") or m.get("name"))]
        return sorted(set(names))[:200]
