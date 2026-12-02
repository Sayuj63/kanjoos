"""FastAPI app: JSON API under /api, plus the static single-page UI from /public."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from engine import guard  # noqa: E402
from engine.examples import EXAMPLES  # noqa: E402
from engine.groq_client import LLMError, api_key  # noqa: E402
from engine.tokens import count_tokens  # noqa: E402
from engine.strategies import output_test, reduce_prompt  # noqa: E402

app = FastAPI(title="Kanjoos - Prompt Reducer", docs_url="/api/docs", openapi_url="/api/openapi.json")
PUBLIC = ROOT / "public"
STRATEGIES = ("trim", "rewrite", "anchor")


class ReduceIn(BaseModel):
    prompt: str
    strategies: list[str] = Field(default_factory=lambda: list(STRATEGIES))
    llm_check: bool = True


class TestIn(BaseModel):
    original: str
    reduced: str
    sample_input: str = ""


def _client_ip(req: Request) -> str:
    fwd = req.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() if fwd else (req.client.host if req.client else "unknown")


def _err(msg: str, status: int) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


def _length_problem(text: str) -> str | None:
    if len(text.strip()) < guard.MIN_CHARS:
        return f"That prompt is too short to reduce (minimum {guard.MIN_CHARS} characters)."
    if len(text) > guard.MAX_CHARS:
        return f"Prompts are limited to {guard.MAX_CHARS:,} characters on this demo (yours has {len(text):,})."
    return None


@app.get("/api/health")
def health():
    return {"ok": True, "llm_configured": bool(api_key()), "tokenizer_check": count_tokens("hello world")}


@app.get("/api/examples")
def examples():
    return {"examples": EXAMPLES, "max_chars": guard.MAX_CHARS}


@app.post("/api/reduce")
async def reduce(body: ReduceIn, req: Request):
    if problem := _length_problem(body.prompt):
        return _err(problem, 400)
    chosen = [s for s in STRATEGIES if s in body.strategies] or ["trim"]
    uses_llm = any(s != "trim" for s in chosen)
    if uses_llm and (wait := guard.check_rate(_client_ip(req), "reduce")):
        return _err(f"Easy there - Kanjoos is a miser with its free quota too. "
                    f"LLM reductions are limited to {guard.LIMITS['reduce']} per 10 minutes. "
                    f"Try again in {wait // 60 + 1} min, or run only the Trim strategy (no limit).", 429)
    return await reduce_prompt(body.prompt, chosen, body.llm_check)


@app.post("/api/test")
async def test(body: TestIn, req: Request):
    for t in (body.original, body.reduced):
        if len(t) > guard.MAX_CHARS or not t.strip():
            return _err("Both prompts must be non-empty and within the length limit.", 400)
    if len(body.sample_input) > 1500:
        return _err("Sample input is limited to 1,500 characters.", 400)
    if wait := guard.check_rate(_client_ip(req), "test"):
        return _err(f"Output tests are limited to {guard.LIMITS['test']} per 10 minutes. "
                    f"Try again in {wait // 60 + 1} min.", 429)
    try:
        return await output_test(body.original, body.reduced, body.sample_input)
    except LLMError as e:
        return _err(str(e), e.status)


# Locally, FastAPI serves the UI. On Vercel, files in /public are served by the CDN and are
# not inside the function bundle, so "/" just redirects to the CDN copy of index.html.
@app.get("/")
def index():
    page = PUBLIC / "index.html"
    return FileResponse(page) if page.exists() else RedirectResponse("/index.html")


if PUBLIC.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC), name="static")
