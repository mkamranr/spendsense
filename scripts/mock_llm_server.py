#!/usr/bin/env python3
"""A tiny OpenAI-compatible *test double* (standard library only).

It lets you exercise SpendSense's AI plumbing (provider setup, connection test,
privacy gates, categorization, insights) without a GPU or an API key. It is NOT a
language model: it categorizes with a handful of keywords and writes templated text.

    python3 scripts/mock_llm_server.py --port 11434
    # In SpendSense → Settings → LLM Settings → Ollama:
    #   Base URL http://localhost:11434/v1 (or http://host.docker.internal:11434/v1 from Docker), model "mock-model"
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEYWORDS = {
    "FLORAL": "Gifts", "FLOWER": "Gifts", "BAKERY": "Grocery", "TAILOR": "Clothing & Fashion", "BOOK": "Education",
    "VET": "Pets", "DENTAL": "Healthcare", "SALON": "Beauty & Personal Care", "TRADING": "Professional Services",
}


def categorize(data: dict) -> dict:
    codes = {c["name"]: c["code"] for c in data.get("categories", [])}
    results = []
    for t in data.get("transactions", []):
        desc = str(t.get("description", "")).upper()
        name = next((n for k, n in KEYWORDS.items() if k in desc), None)
        if name and name in codes:
            results.append({"i": t["i"], "category": codes[name], "merchant": desc.title()[:40],
                            "confidence": 0.82, "reason": f"description mentions {name.lower()}"})
        else:
            results.append({"i": t["i"], "category": None, "confidence": 0.2, "reason": "not sure"})
    return {"results": results}


def insights(data: dict) -> dict:
    cur, totals, cats = data.get("currency", ""), data.get("totals", {}), data.get("categories", [])
    obs = [{"title": f"{c['name']} share", "detail": f"{c['name']} was {c['share_pct']}% of spending ({c['amount']} {cur}).", "category": c["name"]}
           for c in cats[:3] if c.get("amount", 0) > 0]
    change = totals.get("change_pct")
    summary = f"Net spending was {totals.get('net_spend')} {cur} across {totals.get('transactions')} transactions."
    if change is not None:
        summary += f" That is {change}% compared with the previous period."
    return {"summary": summary + " (Mock server — templated text.)", "observations": obs}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            return self._send(200, {"object": "list", "data": [{"id": "mock-model", "object": "model"}]})
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._send(404, {"error": "not found"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        system, user = body["messages"][0]["content"], body["messages"][-1]["content"]
        try:
            data = json.loads(user)
        except ValueError:
            data = {}
        if data == {"ping": 1}:
            reply = {"ok": True}
        elif "categorize" in system:
            reply = categorize(data)
        else:
            reply = insights(data)
        self._send(200, {"id": "mock", "object": "chat.completion", "model": body.get("model", "mock-model"),
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": json.dumps(reply)}, "finish_reason": "stop"}]})

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"[mock-llm] {self.command} {self.path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=11434)
    a = ap.parse_args()
    print(f"Mock OpenAI-compatible server on http://{a.host}:{a.port}/v1 (model: mock-model)")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
