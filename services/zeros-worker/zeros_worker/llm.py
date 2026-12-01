"""A small OpenAI-compatible chat client for planning and critique, reusing the keys the app already has (ZEROS_B_URL / ZEROS_B_KEYS / ZEROS_B_MODELS).

Overrides: ZEROS_WORKER_LLM_URL, ZEROS_WORKER_LLM_KEYS (or _KEY), ZEROS_WORKER_LLM_MODELS (or _MODEL). No paid-API requirement is added: with no URL the
worker plans with its deterministic heuristics. Commercial-safe mode filters the model list exactly like the app does. Standard library only.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from .registry import Registry


class LLMError(RuntimeError):
    pass


def _list(v: str | None) -> list[str]:
    return [p.strip() for p in (v or "").replace("\n", ",").split(",") if p.strip()]


class LLM:
    def __init__(self, url: str, keys: list[str], models: list[str], timeout: float = 60.0, registry: Registry | None = None, env: dict | None = None):
        self.url = url.rstrip("/")
        self.keys = keys or [""]
        env = os.environ if env is None else env
        self.models = [m for m in models if registry.judge(m, env).allowed] if registry else models
        self.blocked = [m for m in models if m not in self.models]
        self.timeout = timeout
        self._k = 0
        if not self.models:
            raise LLMError("no usable model: " + ("Commercial-safe mode blocked every configured model" if self.blocked else "none configured"))

    @classmethod
    def from_env(cls, env: dict | None = None, registry: Registry | None = None) -> "LLM | None":
        env = os.environ if env is None else env
        url = env.get("ZEROS_WORKER_LLM_URL") or env.get("ZEROS_B_URL") or ""
        if not url:
            return None
        keys = _list(env.get("ZEROS_WORKER_LLM_KEYS") or env.get("ZEROS_WORKER_LLM_KEY") or env.get("ZEROS_B_KEYS") or env.get("ZEROS_B_KEY"))
        models = _list(env.get("ZEROS_WORKER_LLM_MODELS") or env.get("ZEROS_WORKER_LLM_MODEL") or env.get("ZEROS_B_MODELS") or env.get("ZEROS_B_FAST_MODELS"))
        if not models:
            return None
        try:
            return cls(url, keys, models, registry=registry, env=env)
        except LLMError:
            return None

    def chat(self, messages: list[dict], max_tokens: int = 1500, temperature: float = 0.7, json_mode: bool = False) -> str:
        last: Exception | None = None
        for model in self.models:
            for attempt in range(max(2, len(self.keys))):
                key = self.keys[self._k % len(self.keys)]
                body = {"model": model, "messages": messages, "max_completion_tokens": max_tokens, "temperature": temperature}
                if json_mode:
                    body["response_format"] = {"type": "json_object"}
                req = urllib.request.Request(self.url + "/chat/completions", data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {key}"} if key else {})})
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as r:
                        data = json.loads(r.read().decode())
                    return data["choices"][0]["message"]["content"] or ""
                except urllib.error.HTTPError as e:
                    last = e
                    if e.code in (401, 403, 429) or e.code >= 500:
                        self._k += 1                       # rotate to the next key, as the app does
                        time.sleep(0.05 * (attempt + 1))
                        continue
                    break                                  # a 400 means this model rejected the request: try the next model
                except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as e:
                    last = e
                    self._k += 1
        raise LLMError(f"the language model did not answer: {last}")

    def json(self, system: str, user: str, max_tokens: int = 1500) -> dict:
        text = self.chat([{"role": "system", "content": system + " Reply with one JSON object and nothing else."}, {"role": "user", "content": user}], max_tokens=max_tokens, temperature=0.4, json_mode=True)
        return parse_json(text)


def parse_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        v = json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            raise LLMError("the reply held no JSON object")
        try:
            v = json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise LLMError(f"the reply held invalid JSON: {e}") from e
    if not isinstance(v, dict):
        raise LLMError("the reply JSON was not an object")
    return v
