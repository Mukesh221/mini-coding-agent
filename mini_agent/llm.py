"""LLM clients: any OpenAI-compatible chat endpoint, plus a scripted mock for offline runs."""

import json
import os
import random
import time
import urllib.error
import urllib.request
from pathlib import Path

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
MOCK_SEPARATOR = "=== NEXT RESPONSE ==="


class LLMError(Exception):
    pass


class OpenAICompatibleLLM:
    """Works with OpenAI, Ollama, LM Studio, vLLM, etc. via /chat/completions."""

    def __init__(self, model: str, api_key: str = "", base_url: str = "https://api.openai.com/v1",
                 timeout: float = 120, max_retries: int = 3):
        self.model = model
        self.api_key = api_key
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.timeout = timeout
        self.max_retries = max_retries

    def complete(self, messages: list[dict]) -> str:
        body = json.dumps({"model": self.model, "messages": messages, "temperature": 0}).encode()
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = json.load(response)
                return data["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                if e.code not in RETRYABLE_STATUS or attempt == self.max_retries:
                    raise LLMError(f"HTTP {e.code}: {e.read()[:500]!r}") from e
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == self.max_retries:
                    raise LLMError(f"cannot reach {self.url}: {e}") from e
            except (KeyError, IndexError, json.JSONDecodeError) as e:
                raise LLMError(f"unexpected response shape: {e}") from e
            # Exponential backoff with jitter.
            time.sleep(2 ** attempt + random.random())
        raise LLMError("unreachable")


class MockLLM:
    """Returns scripted responses in order. Used for demos and tests."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[list[dict]] = []

    def complete(self, messages: list[dict]) -> str:
        self.calls.append([dict(m) for m in messages])
        if not self.responses:
            raise LLMError("MockLLM has no more scripted responses")
        return self.responses.pop(0)

    @classmethod
    def from_file(cls, path: str) -> "MockLLM":
        text = Path(path).read_text(encoding="utf-8")
        return cls([part.strip("\n") for part in text.split(MOCK_SEPARATOR)])


def make_llm(spec: str):
    """'mock:<file>' or 'openai' (reads OPENAI_API_KEY, OPENAI_BASE_URL, MINI_AGENT_MODEL)."""
    if spec.startswith("mock:"):
        return MockLLM.from_file(spec[len("mock:"):])
    if spec == "openai":
        return OpenAICompatibleLLM(
            model=os.environ.get("MINI_AGENT_MODEL", "gpt-4o-mini"),
            api_key=os.environ.get("OPENAI_API_KEY", ""),
            base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        )
    raise ValueError(f"unknown LLM spec: {spec!r} (use 'openai' or 'mock:<file>')")
