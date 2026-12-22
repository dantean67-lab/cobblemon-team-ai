"""The one HTTP call to Groq (Stage 3B). Everything else about the explanation is in engine/explain.py
(pure logic) and engine/explain_service.py (cache, daily stop, one regeneration).

Safety: errors carry only a short kind, never the key, the headers or the original exception (whose text
could quote a header)."""
from __future__ import annotations

import requests

URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"
TIMEOUT = 30  # seconds


class GroqError(Exception):
    """kind: timeout | network | auth | rate_limit | bad_json | http. retry_after: seconds (429 only)."""

    def __init__(self, kind: str, retry_after: float | None = None):
        super().__init__(kind)
        self.kind = kind
        self.retry_after = retry_after


def _retry_after(resp) -> float | None:
    try:
        return max(0.0, float(resp.headers.get("retry-after")))
    except (TypeError, ValueError):
        return None


def request_body(messages: list[dict], schema: dict) -> dict:
    return {
        "model": MODEL, "messages": messages, "temperature": 0.3, "reasoning_effort": "low",
        "include_reasoning": False, "max_completion_tokens": 1500,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "team_explanation", "strict": True, "schema": schema}},
    }


def ask_groq(api_key: str, messages: list[dict], schema: dict) -> str:
    """One request, no retries. Returns the answer's text or raises GroqError."""
    problem, resp = None, None
    try:
        resp = requests.post(URL, headers={"Authorization": f"Bearer {api_key}"}, timeout=TIMEOUT,
                             json=request_body(messages, schema), allow_redirects=False)
    except requests.Timeout:
        problem = "timeout"
    except Exception:  # noqa: BLE001 - connection errors, and a key that isn't a legal header value
        problem = "network"
    if problem:  # raised outside the except block, so the original exception isn't attached
        raise GroqError(problem)
    if resp.status_code == 429:
        raise GroqError("rate_limit", _retry_after(resp))
    if resp.status_code in (401, 403):
        raise GroqError("auth")
    try:
        body = resp.json()
        if resp.status_code == 400 and body["error"].get("code") == "json_validate_failed":
            problem = "bad_json"     # the model's answer didn't fit the schema (e.g. it was cut off)
        elif resp.status_code != 200:
            problem = "http"
        else:
            return str(body["choices"][0]["message"]["content"] or "")
    except Exception:  # noqa: BLE001 - not the documented response shape
        problem = "http"
    raise GroqError(problem)


__all__ = ["ask_groq", "request_body", "GroqError", "URL", "MODEL", "TIMEOUT"]
