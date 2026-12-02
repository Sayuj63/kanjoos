"""Tiny async client for Groq's OpenAI-compatible chat API (plain httpx, no SDK)."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
WRITER_MODEL = os.getenv("KANJOOS_WRITER_MODEL", "openai/gpt-oss-120b")   # rewrites + final judge
CHECKER_MODEL = os.getenv("KANJOOS_CHECKER_MODEL", "openai/gpt-oss-20b")  # rule re-checks + test runs
# Groq's free tier limits tokens per minute PER MODEL, so splitting work across two
# models roughly doubles how much one reduction can do before hitting a limit.


class LLMError(Exception):
    """An error with a message that is safe to show to the user."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


def api_key() -> str | None:
    key = os.getenv("GROQ_API_KEY")
    if key:
        return key.strip()
    f = Path(__file__).resolve().parent.parent / ".groq_api_key"   # local dev only, gitignored
    return f.read_text().strip() if f.exists() else None


async def chat(messages: list[dict], *, model: str = WRITER_MODEL, max_tokens: int = 1200,
               temperature: float = 0.2, json_mode: bool = False) -> dict:
    key = api_key()
    if not key:
        raise LLMError("The server has no GROQ_API_KEY configured, so LLM strategies are off.", 503)
    body: dict = {"model": model, "messages": messages, "max_tokens": max_tokens,
                  "temperature": temperature}
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"          # keep hidden reasoning short = fewer tokens
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=45) as client:
                r = await client.post(GROQ_URL, json=body, headers={"Authorization": f"Bearer {key}"})
        except httpx.TimeoutException:
            raise LLMError("Groq took too long to answer. Please try again.", 504)
        except httpx.HTTPError:
            raise LLMError("Could not reach Groq. Please try again in a moment.", 502)
        # A short per-minute limit: wait it out once instead of failing straight away.
        wait_s = float(r.headers.get("retry-after", "0") or 0)
        if r.status_code == 429 and attempt == 0 and wait_s <= 12:
            await asyncio.sleep(wait_s + 0.5)
            continue
        break

    if r.status_code == 429:
        wait = r.headers.get("retry-after", "")
        hint = f" Try again in about {int(float(wait)) + 1} seconds." if wait else " Try again in a minute."
        raise LLMError("Kanjoos is on Groq's free tier and just hit its per-minute token limit." + hint, 429)
    if r.status_code >= 400:
        raise LLMError(f"Groq returned an error (HTTP {r.status_code}). Please try again.", 502)

    data = r.json()
    msg = data["choices"][0]["message"]
    content = (msg.get("content") or "").strip()
    usage = data.get("usage", {})
    return {"content": content, "model": model,
            "tokens": usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0),
            "finish_reason": data["choices"][0].get("finish_reason")}


def parse_json(text: str) -> dict:
    """Models sometimes wrap JSON in ``` fences; strip them before parsing."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise LLMError("The model returned malformed JSON. Please try again.")
