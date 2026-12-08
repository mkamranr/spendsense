"""Real-world model replies (OpenRouter and friends): reasoning blocks, prose and code
fences around the JSON, and replies cut off at the token limit."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm import openai_compatible
from app.llm.base import LLMError
from app.llm.openai_compatible import extract_json
from tests.test_ai import MockLLM, enable, provider, stmt

MANY = [(f"2025-11-{d:02d}", f"ZQX STUDIO {chr(65 + d)}{chr(70 + d)} TRADING", f"{10 + d}.00") for d in range(1, 26)]


class ShapedLLM(MockLLM):
    """MockLLM's answers, reshaped the way real models misbehave."""

    def __init__(self, shape: str, row_limit: int = 99):
        super().__init__()
        self.shape, self.row_limit, self.batches = shape, row_limit, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        resp = super().handler(request)
        if request.url.path.endswith("/models"):
            return resp
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
        user = json.loads(request.content)["messages"][1]["content"]
        n = len(json.loads(user).get("transactions", [])) if user.startswith("{") else 0
        self.batches.append(n)
        finish = "stop"
        if self.shape == "reasoning":
            content = ('<think>The user wants {"results": []}? No: one per row, e.g. {"i": 0}. Done.</think>\n'
                       f"Here is the JSON you asked for:\n```json\n{content}\n```\nLet me know if you need {{anything}} else.")
        elif self.shape == "cutoff" and n > self.row_limit:
            content, finish = content[: len(content) // 2], "length"
        elif self.shape == "reasoning_cutoff":
            content, finish = "<think>Let me carefully consider each of the transactions one by one, starting with", "length"
        body["choices"][0]["message"]["content"] = content
        body["choices"][0]["finish_reason"] = finish
        return httpx.Response(200, json=body)


def use(mock: MockLLM):
    openai_compatible.TRANSPORT = httpx.MockTransport(mock.handler)


@pytest.fixture(autouse=True)
def _reset_transport():
    yield
    openai_compatible.TRANSPORT = None


def setup(client: TestClient, auth: dict, mock: MockLLM, rows=MANY):
    use(mock)
    provider(client, auth)
    stmt(client, auth, rows)  # uploaded before AI is on: everything stays uncategorized
    enable(client, auth)
    mock.batches.clear()


def test_extract_json_ignores_reasoning_prose_and_fences():
    text = '<think>maybe {"x": 1}</think>Sure! {not json} ```json\n{"results": [{"i": 0}]}\n``` bye {}'
    assert extract_json(text, "results") == {"results": [{"i": 0}]}
    assert extract_json('Answer: {"summary": "ok", "observations": []} Thanks') == {"summary": "ok", "observations": []}
    with pytest.raises(LLMError) as e:
        extract_json('{"results": [{"i": 0, "category": "c1"')
    assert e.value.kind == "bad_output"
    with pytest.raises(LLMError) as e:
        extract_json("<think>still thinking about {it}")
    assert e.value.kind == "truncated"


def test_reasoning_model_reply_is_understood(client: TestClient, auth: dict):
    mock = ShapedLLM("reasoning")
    setup(client, auth, mock)
    r = client.post("/api/v1/ai/categorize", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == len(MANY)


def test_token_budget_grows_with_the_batch(client: TestClient, auth: dict):
    mock = ShapedLLM("plain")
    setup(client, auth, mock)
    client.post("/api/v1/ai/categorize", headers=auth)
    sizes = [(len(json.loads(q["body"]["messages"][1]["content"])["transactions"]), q["body"]["max_tokens"])
             for q in mock.requests if "transactions" in q["body"]["messages"][1]["content"]]
    assert sizes[0] == (20, 20 * 70 + 200)  # not the 800 default, which a 20-row reply overflows


def test_cut_off_replies_are_retried_in_smaller_batches(client: TestClient, auth: dict):
    mock = ShapedLLM("cutoff", row_limit=6)  # this "model" can only finish 6 rows per reply
    setup(client, auth, mock)
    r = client.post("/api/v1/ai/categorize", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == len(MANY) and "errors" not in r.json()
    assert max(n for n in mock.batches[mock.batches.index(20) + 1:] if n) <= 10  # split until it fits


def test_a_reply_that_never_fits_explains_what_to_do(client: TestClient, auth: dict):
    mock = ShapedLLM("reasoning_cutoff")
    setup(client, auth, mock, rows=MANY[:3])
    r = client.post("/api/v1/ai/categorize", headers=auth)
    assert r.status_code == 400
    msg = r.json()["error"]["message"]
    assert "cut off" in msg and "Max tokens" in msg and "malformed" not in msg
