"""Runs the three reduction strategies and the faithfulness check.

    TRIM    rules.py only                          (deterministic, free, instant)
    REWRITE one LLM call, told to keep every constraint   (the "just ask the AI" baseline)
    ANCHOR  TRIM -> extractive prune -> LLM polish that is GIVEN the checklist to keep

Then every result goes through the same checklist (constraints.py), and rules the
lexical check is unsure about get a second opinion from a smaller LLM judge.
"""

from __future__ import annotations

import asyncio
import difflib
import random
import re
import time

from . import constraints, extractive, rules
from .groq_client import CHECKER_MODEL, WRITER_MODEL, LLMError, chat, parse_json
from .text import content_stems, normalize
from .tokens import count_tokens

COMPRESS_SYSTEM = """You compress prompts for large language models.
Rewrite the PROMPT so it uses as few tokens as possible, while a model following it would still produce the same answer.

KEEP, exactly:
- every instruction and constraint, with its strength (must / never / only / exactly / at least / at most)
- every negation ("do not", "never", "no")
- every number with its unit, every name, brand, product, place, quoted phrase, code identifier, URL and email, copied character for character
- every output-format requirement (length, structure, language, markup)
- the role or persona, and any facts the answer depends on

REMOVE: greetings, politeness, thanks, filler words, repeated instructions, and background that would not change the answer.

STYLE: short imperative sentences or a compact list. Keep the original language.
Do NOT answer or carry out the prompt. Do NOT add new instructions. Output ONLY the compressed prompt."""

RECHECK_SYSTEM = """You are a strict auditor. You get a REDUCED prompt and a list of RULES from the original prompt.
For each rule decide if the REDUCED prompt still requires the same thing, with the same strength and the same negation.
A rule is kept even if reworded or merged with another rule. It is NOT kept if it is missing, weakened, or its meaning flipped.
Return JSON: {"results": [{"id": "<rule id>", "kept": true|false, "evidence": "<exact short quote from REDUCED that keeps it, or empty>"}]}"""

JUDGE_SYSTEM = """You compare two answers produced by the same model from two versions of a prompt (an original and a shortened one).
Decide whether a user would consider the two answers equivalent: same task done, same constraints obeyed (format, length, rules, facts, names, numbers). Wording differences do not matter.
Return JSON: {"score": <integer 0-10, 10 = fully equivalent>, "verdict": "equivalent" | "minor differences" | "not equivalent", "differences": ["<short point>", ...max 4], "better": "1" | "2" | "same"}"""


# ------------------------------------------------------------------------------- helpers

def diff_segments(a: str, b: str) -> list[dict]:
    """Word-level diff: [{op: eq|del|ins, text}] used for the red-pen view in the UI."""
    tok = re.compile(r"\s+|\w+|[^\w\s]")
    ta, tb = tok.findall(a), tok.findall(b)
    out: list[dict] = []

    def push(op: str, text: str) -> None:
        if not text:
            return
        if out and out[-1]["op"] == op:
            out[-1]["text"] += text
        else:
            out.append({"op": op, "text": text})

    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            push("eq", "".join(ta[i1:i2]))
        else:
            push("del", "".join(ta[i1:i2]))
            push("ins", "".join(tb[j1:j2]))
    return out


def _quote_found(quote: str, reduced: str) -> bool:
    norm = lambda s: re.sub(r"\s+", " ", s.lower()).strip(" .\"'")
    q = norm(normalize(quote))
    if not q:
        return False
    if q in norm(normalize(reduced)):
        return True
    qs = content_stems(quote)
    return bool(qs) and len(qs & content_stems(reduced)) / len(qs) >= 0.8


async def _llm_compress(prompt: str, checklist: list[constraints.Item] | None = None) -> dict:
    user = f"PROMPT:\n<<<\n{prompt}\n>>>"
    if checklist:
        must = "\n".join(f"- [{it.type}] {it.text}" for it in checklist)
        user += ("\n\nThe prompt was already pre-trimmed. MUST-KEEP CHECKLIST (every item must still be "
                 "present: numbers/names/formats verbatim, rules with the same meaning and negation):\n" + must)
    budget = min(4000, count_tokens(prompt) + 900)
    res = await chat([{"role": "system", "content": COMPRESS_SYSTEM}, {"role": "user", "content": user}],
                     model=WRITER_MODEL, max_tokens=budget, temperature=0.1)
    text = re.sub(r"^<<<\s*|\s*>>>$", "", res["content"]).strip()
    text = re.sub(r"^(?:compressed prompt|prompt)\s*:\s*", "", text, flags=re.I)
    if not text:
        raise LLMError("The model returned an empty rewrite. Please try again.")
    return {"text": text, "llm_tokens": res["tokens"]}


async def _recheck_rules(results: list[dict], reduced: str) -> int:
    """Send rules that failed or were unsure in the lexical check to the checker LLM.
    A 'kept' verdict only counts if its evidence quote really exists in the reduced prompt."""
    todo = [r for r in results if r["type"] == "RULE" and r["status"] != "pass"]
    if not todo:
        return 0
    payload = "\n".join(f'{r["id"]}: {r["text"]}' for r in todo)
    res = await chat([{"role": "system", "content": RECHECK_SYSTEM},
                      {"role": "user", "content": f"REDUCED:\n<<<\n{reduced}\n>>>\n\nRULES:\n{payload}"}],
                     model=CHECKER_MODEL, max_tokens=1500, temperature=0, json_mode=True)
    verdicts = {str(v.get("id")): v for v in parse_json(res["content"]).get("results", [])}
    for r in todo:
        v = verdicts.get(r["id"])
        if not v:
            continue
        evidence = str(v.get("evidence") or "")
        if v.get("kept") and _quote_found(evidence, reduced):
            r.update(status="pass", method="llm judge", evidence=evidence[:220])
        elif v.get("kept"):
            r.update(method="llm judge", note="judge said kept but its quote was not found")
        else:
            r.update(status="fail", method="llm judge", note="judge: missing or changed")
        if r["status"] == "pass":
            r.pop("note", None)
    for r in results:
        if r["status"] == "unsure":
            r["status"] = "fail"
    return res["tokens"]


# ------------------------------------------------------------------------------- strategies

async def run_strategy(name: str, prompt: str, items: list[constraints.Item]) -> dict:
    t0 = time.perf_counter()
    out: dict = {"strategy": name, "llm_tokens": 0}
    if name == "trim":
        r = rules.trim(prompt)
        out.update(text=r["text"], details={"rules_fired": r["rules_fired"]})
    elif name == "rewrite":
        r = await _llm_compress(prompt)
        out.update(text=r["text"], llm_tokens=r["llm_tokens"], details={"model": WRITER_MODEL})
    elif name == "anchor":
        trimmed = rules.trim(prompt)
        pruned = extractive.prune(trimmed["text"], items)
        r = await _llm_compress(pruned["text"], checklist=items)
        out.update(text=r["text"], llm_tokens=r["llm_tokens"],
                   details={"model": WRITER_MODEL, "pre_trim_tokens": count_tokens(pruned["text"]),
                            "dropped_sentences": pruned["dropped"], "rules_fired": trimmed["rules_fired"]})
    else:
        raise ValueError(name)
    out["ms_reduce"] = int((time.perf_counter() - t0) * 1000)
    return out


async def check(out: dict, items: list[constraints.Item], use_llm: bool) -> dict:
    results = constraints.verify(items, out["text"])
    out["judge_error"] = None
    if use_llm:
        try:
            out["llm_tokens"] += await _recheck_rules(results, out["text"])
        except LLMError as e:
            out["judge_error"] = str(e)
    else:
        for r in results:
            if r["status"] == "unsure":
                r["status"] = "partial"
    if out["strategy"] == "anchor":
        _repair(out, results)
    out["checklist"] = results
    out["faithfulness"] = constraints.summary(results)
    return out


def _repair(out: dict, results: list[dict]) -> None:
    """ANCHOR only: anything still failing is appended verbatim in one short line, so
    the strategy can never silently drop a constraint. Costs a few tokens, but safe."""
    missing = [r for r in results if r["status"] != "pass"]
    if not missing:
        return
    out["text"] = out["text"].rstrip() + "\nAlso keep: " + "; ".join(r["text"].rstrip(".") for r in missing) + "."
    for r in missing:
        r.update(status="pass", method="repaired", note="was lost by the LLM, appended back")
    out["details"]["repaired"] = len(missing)


async def reduce_prompt(prompt: str, strategies: list[str], llm_check: bool) -> dict:
    items = constraints.extract(prompt)
    original_tokens = count_tokens(prompt)

    async def one(name: str) -> dict:
        try:
            out = await run_strategy(name, prompt, items)
        except LLMError as e:
            return {"strategy": name, "error": str(e)}
        out = await check(out, items, llm_check and name != "trim")
        out["tokens"] = count_tokens(out["text"])
        out["saved_tokens"] = original_tokens - out["tokens"]
        out["saved_pct"] = round(100 * out["saved_tokens"] / original_tokens, 1) if original_tokens else 0
        out["diff"] = diff_segments(prompt, out["text"])
        return out

    results = await asyncio.gather(*(one(s) for s in strategies))
    return {"original_tokens": original_tokens, "checklist": [vars(i) for i in items],
            "results": list(results), "models": {"writer": WRITER_MODEL, "checker": CHECKER_MODEL}}


# ------------------------------------------------------------------------------- output test

async def output_test(original: str, reduced: str, sample_input: str) -> dict:
    """Run both prompts through the model, then let a judge compare the two answers.
    The judge sees them in random order (as answer 1 and 2) to reduce position bias."""

    def msgs(p: str) -> list[dict]:
        if sample_input.strip():
            return [{"role": "system", "content": p}, {"role": "user", "content": sample_input}]
        return [{"role": "user", "content": p}]

    a, b = await asyncio.gather(
        chat(msgs(original), model=CHECKER_MODEL, max_tokens=1400, temperature=0),
        chat(msgs(reduced), model=CHECKER_MODEL, max_tokens=1400, temperature=0),
    )
    swap = random.random() < 0.5
    first, second = (b, a) if swap else (a, b)
    judge = await chat(
        [{"role": "system", "content": JUDGE_SYSTEM},
         {"role": "user", "content": f"ORIGINAL PROMPT (for context):\n<<<\n{original}\n>>>\n"
                                     + (f"\nUSER MESSAGE:\n{sample_input}\n" if sample_input.strip() else "")
                                     + f"\nANSWER 1:\n<<<\n{first['content']}\n>>>\n\nANSWER 2:\n<<<\n{second['content']}\n>>>"}],
        model=WRITER_MODEL, max_tokens=1200, temperature=0, json_mode=True)
    verdict = parse_json(judge["content"])
    better = str(verdict.get("better", "same"))
    if better in ("1", "2"):
        better = ("reduced" if better == "1" else "original") if swap else ("original" if better == "1" else "reduced")
    return {"original_output": a["content"], "reduced_output": b["content"],
            "score": verdict.get("score"), "verdict": verdict.get("verdict"),
            "differences": verdict.get("differences", [])[:4], "better": better, "shown_swapped": swap,
            "llm_tokens": a["tokens"] + b["tokens"] + judge["tokens"]}
