"""Replaceable intelligence boundary. The built-in transport permits loopback only."""
from __future__ import annotations

import json
from typing import Protocol
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class IntelligenceError(RuntimeError):
    """Transport or response error; intentionally does not echo private payloads."""


class IntelligenceBus(Protocol):
    def complete(self, messages: list[dict[str, str]], *,
                 max_tokens: int, temperature: float) -> str: ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LMStudioAdapter:
    """OpenAI-compatible chat completions via localhost, without third-party SDK."""

    def __init__(self, base_url: str = "http://localhost:1234/v1",
                 model: str = "qwen3-8b", timeout: float = 120):
        url = urlsplit(base_url)
        if (url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"}
                or url.username or url.password or url.query or url.fragment
                or url.path.rstrip("/") != "/v1"):
            raise ValueError("LM Studio requires a local http://localhost:PORT/v1 address")
        if not model.strip() or timeout <= 0:
            raise ValueError("model and positive timeout required")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def complete(self, messages: list[dict[str, str]], *,
                 max_tokens: int = 512, temperature: float = 0.3) -> str:
        # Qwen3's optional non-thinking switch is transport-specific and never
        # written back to history. Other model families receive the plain prompt.
        payload_messages = [dict(m) for m in messages]
        if self.model.lower().startswith("qwen3") and payload_messages[-1]["role"] == "user":
            payload_messages[-1]["content"] += "\n/no_think"
        body = json.dumps({
            "model": self.model, "messages": payload_messages,
            "temperature": temperature, "max_tokens": max_tokens, "stream": False,
        }, ensure_ascii=False).encode("utf-8")
        req = Request(self.base_url + "/chat/completions", data=body,
                      headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self.opener.open(req, timeout=self.timeout) as response:
                raw = response.read(1_048_577)
            if len(raw) > 1_048_576:
                raise IntelligenceError("LM Studio returned an oversized response")
            result = json.loads(raw)
            choice = result["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise IntelligenceError("Model did not finish normally")
            answer = choice["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise IntelligenceError("Model returned no readable answer")
            return answer.strip()
        except (URLError, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            raise IntelligenceError("LM Studio request failed; check server, model and context") from exc
