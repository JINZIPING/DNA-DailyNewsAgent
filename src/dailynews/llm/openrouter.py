from __future__ import annotations

import json
import os
from urllib import error, request

from dailynews.core.retry import http_error_body, with_retries


class OpenRouterClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("OPENROUTER_API_KEY", "")
        self.base_url = (base_url or os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")).rstrip("/")
        self.model = model or os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-v4-flash")
        if not self.api_key:
            raise RuntimeError("Environment variable 'OPENROUTER_API_KEY' is required.")

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, object]:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "reasoning": {"effort": "low"},
            "response_format": {"type": "json_object"},
            "max_tokens": 8000,
        }
        api_request = request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "X-Title": "DNA Daily News Agent",
            },
            method="POST",
        )

        def call() -> dict[str, object]:
            with request.urlopen(api_request, timeout=120) as response:
                return json.loads(response.read().decode("utf-8"))

        try:
            response_payload = with_retries(call, label="OpenRouter")
        except error.HTTPError as exc:
            raise RuntimeError(f"OpenRouter request failed: {http_error_body(exc)}") from exc
        except TimeoutError as exc:
            raise RuntimeError("OpenRouter request timed out.") from exc

        choice = response_payload["choices"][0]
        usage = response_payload.get("usage")
        if not isinstance(usage, dict):
            usage = {}
        details = usage.get("completion_tokens_details")
        reasoning_tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None
        print(
            f"OpenRouter usage: prompt={usage.get('prompt_tokens')} completion={usage.get('completion_tokens')} "
            f"reasoning={reasoning_tokens} finish_reason={choice.get('finish_reason')}"
        )
        if choice.get("finish_reason") == "length":
            raise RuntimeError("OpenRouter response was cut off by max_tokens.")
        content = choice["message"].get("content")
        if not content:
            raise RuntimeError("OpenRouter returned no visible content.")
        try:
            result = _parse_json_object(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError("OpenRouter returned invalid JSON.") from exc
        if not isinstance(result, dict):
            raise RuntimeError("OpenRouter JSON response must be an object.")
        return result


def _parse_json_object(content: str) -> object:
    start, end = content.find("{"), content.rfind("}")
    return json.loads(content[start : end + 1] if 0 <= start < end else content)
