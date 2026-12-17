"""OpenAI-compatible chat completions. Groq, OpenAI, and proxies all fit."""

from __future__ import annotations

import json

import httpx

from app.config import get_settings


def complete_json(system: str, user: str) -> dict | None:
    settings = get_settings()
    if not settings.llm_enabled:
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(40.0, connect=3.0)) as client:
            response = client.post(
                f"{settings.resolved_llm_base_url}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key.strip()}", "Content-Type": "application/json"},
                json={
                    "model": settings.resolved_llm_model,
                    "temperature": 0.2,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
        if response.status_code >= 300:
            return None
        content = response.json()["choices"][0]["message"]["content"]
        return json.loads(content)
    except (httpx.HTTPError, KeyError, json.JSONDecodeError, IndexError):
        return None
