# Kanjoos: Prompt Reducer

**GitHub:** https://github.com/Sayuj63/kanjoos

> *Kanjoos* (कंजूस) is Hindi for "miser". This app is stingy with tokens but generous with meaning.

**Quick start (runs on your laptop):**

```bash
git clone https://github.com/Sayuj63/kanjoos && cd kanjoos
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt uvicorn
export GROQ_API_KEY=your-groq-key        # free key from console.groq.com (Trim works without it)
uvicorn api.index:app --port 8000  # then open http://localhost:8000
```

![Kanjoos after reducing the Shopify example prompt](docs/screenshots/18-full-page-desktop.png)

## The problem

People write prompts the way they write emails: greetings, "please", "it is very important to note that", the same rule said twice. Every one of those words is a token. Tokens cost money on every call, add latency, and use up the context window. A system prompt sent 1,000 times a day pays for its filler 1,000 times a day.

Shortening a prompt is easy. The hard part is knowing that the short prompt still says everything that matters. If "never mention competitor brands" gets lost, or "under 150 words" turns into "short", the cheap prompt is worse than useless.

So Kanjoos does two jobs:
1. **Reduce** the prompt with three different strategies you can compare side by side.
2. **Prove** what survived, with a checklist of the prompt's hard constraints and a pass/fail for each one.

## Features

- **Three reduction strategies** side by side: Trim (rule-based, no AI), Rewrite (one LLM call), Anchor (hybrid: rules, then sentence pruning, then an LLM polish that is given the checklist, then repair).
- **Exact token counts** with the real `o200k_base` tokenizer (the tokenizer family of the gpt-oss models we use), plus % saved.
- **Cost ledger:** saving per month at your price and call volume, and a "pays back after N calls" number, because the LLM strategies spend tokens to do the reducing.
- **Faithfulness checklist:** rules, numbers, names and format requirements are pulled out of the original prompt and checked one by one in each reduced prompt. Pass/fail per item, plus how it was checked.
- **LLM second opinion** for rules that were reworded, which must quote its evidence from the reduced prompt (the quote is verified, so the judge cannot make one up).
- **Output test:** run the original and the reduced prompt through the model, and a judge LLM scores whether the two answers are equivalent (answers are shown in random order to avoid position bias).
- **Red-pen diff:** removed words are struck through in red, added words underlined in green.
- **Four built-in examples:** Shopify product description, Python coding task, customer-support system prompt (with a sample customer message), research summary.
- **Abuse protection** (in case it is ever hosted publicly): 8,000 character limit, per-IP rate limit, friendly messages when Groq's free tier is busy.
- Works on phones (single column) and supports dark mode.

## Screenshots

All screenshots were taken from the app running locally (`uvicorn`, port 8077). Full set in [`docs/screenshots/`](docs/screenshots).

### Input and examples
| | |
|---|---|
| ![](docs/screenshots/01-start-screen.png) **01** Empty start screen: paste a prompt or pick an example. | ![](docs/screenshots/02-example-shopify.png) **02** Example: long Shopify product-description prompt. |
| ![](docs/screenshots/03-example-coding.png) **03** Example: Python coding task. | ![](docs/screenshots/04-example-support.png) **04** Example: customer-support system prompt, with a sample customer message for the output test. |
| ![](docs/screenshots/05-example-research.png) **05** Example: research summary request. | ![](docs/screenshots/15-error-too-short.png) **15** Friendly error when the prompt is too short. |

### What must survive (the checklist)
![](docs/screenshots/06-checklist-extracted.png)
**06** The typed checklist (RULE / NUMBER / ENTITY / FORMAT) pulled out of the Shopify prompt by regex, with no AI.

### Side-by-side comparison
![](docs/screenshots/07-ledger-comparison.png)
**07** The ledger: tokens, % saved, checklist items kept, tokens spent reducing, pay-back point and monthly saving for each strategy. The "Kanjoos pick" stamp goes to the biggest saving that kept everything.

![](docs/screenshots/08-side-by-side-diff.png)
**08** The three strategies side by side, each with a red-pen diff (struck-through red = removed, underlined green = added).

### Each strategy
| | | |
|---|---|---|
| ![](docs/screenshots/09-trim-rules-fired.png) **09** Trim: which phrase rules fired and how often. | ![](docs/screenshots/10-rewrite-clean-output.png) **10** Rewrite: the clean reduced prompt, ready to copy. | ![](docs/screenshots/11-anchor-pruning-and-repair.png) **11** Anchor: sentences the pruner dropped (with importance scores) and items the repair step appended back. |

### Faithfulness check
| | |
|---|---|
| ![](docs/screenshots/12-faithfulness-checklist-fail.png) **12** A FAIL: the plain LLM rewrite dropped the entity "SEO". Each row shows how it was checked and the evidence sentence. | ![](docs/screenshots/13-faithfulness-checklist-pass.png) **13** Anchor keeps every item; reworded rules are confirmed by the LLM second opinion with a verified quote. |

### Output test
![](docs/screenshots/14-output-test.png)
**14** Original and reduced support prompts are run on the same customer message; a judge scores the two answers 0-10 for equivalence and lists the differences.

### Mobile
| | |
|---|---|
| ![](docs/screenshots/16-mobile-input.png) **16** Mobile input (390 px wide). | ![](docs/screenshots/17-mobile-results.png) **17** Mobile results: the ledger scrolls sideways, cards stack. |

## Architecture

```mermaid
flowchart LR
    UI["Browser<br/>public/index.html + app.js"] -->|POST /api/reduce| API["FastAPI<br/>api/index.py"]
    UI -->|POST /api/test| API
    API --> G["guard.py<br/>length + rate limit"]
    API --> X["constraints.extract<br/>typed checklist (regex)"]
    X --> S1["Trim<br/>rules.py"]
    X --> S2["Rewrite<br/>1 LLM call"]
    X --> S3["Anchor<br/>rules → extractive.py → LLM + checklist"]
    S1 & S2 & S3 --> V["constraints.verify<br/>exact + lexical checks"]
    V -->|unsure rules| J["LLM second opinion<br/>quote must exist"]
    V --> R["tokens.py counts · diff · ledger"]
    S2 & S3 & J -.-> GROQ[("Groq API<br/>gpt-oss-120b / gpt-oss-20b")]
```

Locally, FastAPI serves both the API and the files in `public/`. (The repo also contains a `vercel.json` so it can be deployed as a serverless function later, but the project is meant to be run locally.)

```
kanjoos/
├── api/index.py          FastAPI routes: /api/reduce, /api/test, /api/examples, /api/health
├── engine/
│   ├── tokens.py         o200k_base tokenizer loaded from data/ (no download at runtime)
│   ├── text.py           parsing into lines/sentences, stop-words, stemming, normalisation
│   ├── rules.py          Strategy 1: Trim
│   ├── extractive.py     Strategy 3 step 2: constraint-anchored sentence pruning
│   ├── constraints.py    checklist extraction + verification
│   ├── strategies.py     runs strategies, LLM prompts, rule re-check, repair, output test
│   ├── groq_client.py    small async client for Groq (httpx), friendly errors
│   ├── guard.py          length limit + sliding-window rate limit
│   └── examples.py       the 4 built-in prompts
├── public/               index.html, styles.css, app.js (no framework)
├── data/o200k_base.tiktoken
└── tests/test_engine.py  8 tests for the deterministic parts
```

## How each strategy works

### 1. Trim (rule-based, deterministic, free)
1. Protect `inline code`, "quoted text", URLs and emails by masking them, so no rule can change them.
2. Apply a table of about 35 phrase rules, each with a label: greetings and sign-offs ("Hi there!", "Thanks in advance!!!"), politeness wrappers ("I would like you to", "could you please"), meta-talk ("it is important to note that", "as I mentioned before"), filler words ("basically", "actually") and wordy phrases ("in order to" → "to", "at this point in time" → "now").
3. Drop a sentence if its set of content words overlaps an earlier sentence by 80% or more (Jaccard similarity), which removes repeated instructions.
4. Tidy up whitespace, `**bold**` markers, decorative lines and capitalisation.

It never paraphrases, so it is safe but saves less (usually 10-25%).

### 2. Rewrite (one LLM call)
One call to `openai/gpt-oss-120b` with a strict system prompt: keep every instruction with its strength (must/never/only), every negation, every number, name, quote, URL and format requirement; remove greetings, filler and repetition; do not answer the prompt. This is the "just ask an AI to shorten it" baseline. It saves a lot (40-60%) but sometimes drops a detail, which the checklist catches.

### 3. Anchor (hybrid, the one I designed for this project)
1. Run Trim.
2. **Constraint-anchored pruning** (no AI). A sentence that contains a checklist item, or is a list item, is "anchored" and is never dropped. Every other sentence gets `importance = novelty × density`, where novelty = 1 − (highest word overlap with another sentence) and density = share of non-stop-words. Sentences below 0.30 are dropped.
3. **LLM polish** with the same strict system prompt, but this time the model is also handed the full must-keep checklist.
4. **Verify and repair.** After checking, anything still missing is appended in one short "Also keep: …" line. Anchor therefore can never silently lose a checklist item; the UI says how many items had to be repaired.

## How the faithfulness check works

**Step 1: extract a typed checklist from the original prompt, using regular expressions only (no AI).** Because no AI is involved, the checklist cannot be hallucinated and is the same every time.

| Type | What counts | Example |
|---|---|---|
| RULE | sentences with an obligation word: must, never, always, do not, only, exactly, at least, no more than… | "Never mention competitor brands." |
| NUMBER | numbers with currency/unit | `₹1,499`, `150 words`, `45 hours` |
| ENTITY | quoted text, `code`, URLs, emails, capitalised names that are not just the first word of a sentence | `Mitti & Wick`, `dedupe_orders`, `Jaipur` |
| FORMAT | output-format words | JSON, Markdown, bullet points, H2, British English, type hints |

**Step 2: verify each item in the reduced prompt.**
- NUMBER, ENTITY, FORMAT: exact match after normalisation (look-alike characters made equal: `hand‑poured` with a non-breaking hyphen matches `hand-poured`, `₹1 499` matches `₹1,499`; number words like "three" match `3`).
- RULE: lexical check. Find the reduced sentence that covers the most of the rule's content-word stems. Coverage ≥ 70% and the same polarity (both forbid or both allow) = pass. "No more than 8" is treated as a limit, not a negation.
- Rules that are not a clear pass are sent to `openai/gpt-oss-20b` for a **second opinion**. It must answer in JSON and quote the reduced text that keeps the rule. A "kept" verdict counts only if that quote really exists in the reduced prompt.

**Step 3 (optional): output test.** The original and reduced prompts are both run (for a system prompt, with the sample user message). A judge (`gpt-oss-120b`) compares the two answers and gives a 0-10 equivalence score, a verdict and the main differences. The answers are shown to the judge in random order.

## Token counting and cost

- Tokens are counted with `tiktoken` using the **o200k_base** vocabulary, which is the tokenizer family used by OpenAI's gpt-oss models (the models Kanjoos calls on Groq). The vocabulary file is shipped in `data/` so the serverless function never downloads anything.
- **Price assumption:** the default is **$0.15 per 1 million input tokens**, roughly Groq's listed input price for gpt-oss-120b at the time of writing. It is an editable field, so you can type the price of any model.
- Saved per month = tokens saved per call × calls per day × 30 × price.
- "Pays back after" = tokens the LLM spent on reducing and checking ÷ tokens saved per call. This is approximate: it prices all of them like input tokens.

## Run locally

```bash
cd kanjoos
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt uvicorn pytest
echo "your-groq-key" > .groq_api_key      # or: export GROQ_API_KEY=...
uvicorn api.index:app --reload --port 8000     # open http://localhost:8000
pytest -q                                       # 8 tests, no network needed
```

Trim works without a key. Rewrite, Anchor, the second opinion and the output test need a Groq key.

Optional: the project is Vercel-ready (`vercel.json`); set `GROQ_API_KEY` as an environment variable there if you ever host it.

## Tech stack

| Part | Choice | Why |
|---|---|---|
| Backend | Python 3.12, FastAPI | async (the three strategies run in parallel), automatic request validation, free API docs at `/api/docs` |
| LLM | Groq, `openai/gpt-oss-120b` (rewriting, judging) + `openai/gpt-oss-20b` (re-checks, output test) | very fast, OpenAI-compatible API, free tier. Splitting work across two models doubles the free per-minute token budget |
| HTTP client | httpx | small; no SDK needed |
| Tokenizer | tiktoken + o200k_base | real BPE counts instead of "characters ÷ 4" |
| Frontend | plain HTML, CSS, JavaScript | nothing to build, easy to explain |
| Server | uvicorn (local); Vercel-ready config included | one command to run |

Dependencies are only `fastapi`, `httpx` and `tiktoken`, so the function bundle stays small (no torch or transformers).

## Limitations (honest)

- The checklist extractor is regex-based. It can miss a constraint written in an unusual way, or flag a harmless capitalised word as an entity.
- The lexical rule check uses a crude stemmer; reworded rules often need the LLM second opinion.
- The LLM judges can be lenient. In testing, a judge rated two support replies 9/10 even though one hinted at a refund the prompt forbids.
- The rate limit lives in memory, so it resets when the server restarts, and on a multi-instance host each instance counts separately. A shared store such as Redis would make it global.
- Groq's free tier allows about 8,000 tokens per minute per model, so heavy use shows a "try again in a minute" message.
- The Anchor repair line ("Also keep: …") is safe but not elegant.
