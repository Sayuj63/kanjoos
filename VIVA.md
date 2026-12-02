# Kanjoos: viva questions and answers

Short, honest answers in simple English. Code references are in brackets.

---

**1. What does Kanjoos do, in one line?**
It takes a long prompt, makes it shorter with three different methods, and then checks, item by item, that the important parts of the prompt (rules, numbers, names, formats) are still there.

**2. What is a token?**
A token is the unit an LLM reads and is billed by. It is usually a word or part of a word: "hello world" is 2 tokens, while a rare word may split into 3 or 4. Models have a maximum number of tokens (context window), and APIs charge per million tokens.

**3. How do you count tokens? Why not just divide characters by 4?**
I use `tiktoken` with the `o200k_base` vocabulary, which is a byte-pair-encoding (BPE) tokenizer and the tokenizer family of the gpt-oss models I call. Characters ÷ 4 is only a rough rule; Hindi text, ₹ symbols, code and numbers tokenize very differently. The vocabulary file is shipped in `data/` so nothing is downloaded at run time (`engine/tokens.py`). The UI shows ÷4 only as a live hint while typing and labels it "rough".

**4. Why reduce prompts at all?**
Cost, speed and space. Input tokens are paid on every call, so a system prompt with 200 wasted tokens, called 1,000 times a day, wastes 6 million tokens a month. Shorter prompts are also a little faster and leave more of the context window for real data.

**5. Explain the Trim strategy.**
It is rule-based, with no AI (`engine/rules.py`). First it masks quoted text, inline code, URLs and emails so they cannot be touched. Then it applies a table of about 35 regex rules with labels: delete greetings, politeness ("could you please"), meta-talk ("it is important to note that") and filler ("basically"), and shorten wordy phrases ("in order to" → "to"). Then it removes a sentence if 80% or more of its content words (Jaccard similarity) match an earlier sentence. It is deterministic: the same input always gives the same output.

**6. Explain the Rewrite strategy.**
One call to `openai/gpt-oss-120b` on Groq with a strict system prompt: keep every instruction and its strength, every negation, every number, name and format requirement; remove greetings, filler and repetition; do not answer the prompt. It is the baseline "just ask an AI to shorten it".

**7. Explain the Anchor strategy. What is original about it?**
It combines both ideas and uses the checklist while reducing, not only after. Steps: (1) Trim. (2) Constraint-anchored pruning (`engine/extractive.py`): any sentence that contains a checklist item is "anchored" and never deleted; every other sentence gets importance = novelty × density, and anything under 0.30 is dropped. (3) LLM polish, where the model is given the must-keep checklist. (4) Verify, and append anything still missing in one "Also keep:" line. So it is an extract-then-abstract pipeline with a safety net.

**8. What are novelty and density?**
Novelty = 1 − the highest word-overlap between this sentence and any other sentence; a sentence that repeats others has low novelty. Density = the fraction of its words that are not stop-words; "This is really important to me" has low density. Multiplying them means a sentence is dropped only if it is both repetitive and padded.

**9. How is the faithfulness checklist extracted?**
With regular expressions, no LLM (`engine/constraints.py`). RULE = sentences with obligation words (must, never, always, do not, only, exactly, no more than…). NUMBER = numbers with currency or units. ENTITY = quoted text, code, URLs, emails and capitalised names that are not just the first word of a sentence. FORMAT = words like JSON, Markdown, bullet points, H2, British English. Because it is rule-based, the checklist cannot be hallucinated and is the same every run.

**10. How is each item verified?**
Numbers, entities and formats must appear exactly, after normalising look-alike characters (a non-breaking hyphen equals a normal hyphen, "₹1 499" equals "₹1,499", "three" equals "3"). Rules use a lexical check: find the reduced sentence that contains the most of the rule's content-word stems; 70% coverage with the same polarity (both forbid, or both allow) is a pass.

**11. What does "polarity" mean and why check it?**
Whether the rule forbids something. "Never mention competitors" and "Mention competitors" share almost all their words, so a word-overlap check alone would pass it. Checking for negation words stops that. "No more than 8 words" is treated as a limit, not a ban, so "≤ 8 words" still passes.

**12. What happens when the lexical check is not sure?**
Those rules go to a second LLM (`gpt-oss-20b`) that answers in JSON: kept or not, plus an exact quote from the reduced prompt as evidence. I only accept "kept" if that quote really exists in the reduced prompt. This stops the judge from inventing evidence.

**13. What is the output test?**
It runs the original and the reduced prompt through the model (for a system prompt, with a sample user message), then a judge LLM compares the two answers and gives a 0-10 equivalence score and a list of differences. The checklist tests the prompt text; the output test tests the behaviour.

**14. How do you reduce bias in the LLM judge?**
LLM judges often prefer whichever answer comes first. So the two answers are shown in random order as "Answer 1" and "Answer 2", and I map the verdict back afterwards. Temperature is 0 for the judge. It is still an LLM, so it can still be wrong.

**15. Why is the cost shown with "pays back after N calls"?**
The LLM strategies spend tokens to do the reduction and checking. If Rewrite spends 1,400 tokens to save 200 per call, it pays for itself after 7 calls. That is honest accounting: reducing a prompt you will use once is not worth it; reducing a system prompt used thousands of times is. The price assumption is $0.15 per million input tokens (Groq's gpt-oss-120b input price) and can be edited.

**16. Results in one example?**
For the Shopify prompt (391 tokens): Trim saved about 14% and kept 32/32 items; Rewrite saved about 54% but dropped one item ("SEO"); Anchor saved about 53% and kept 32/32 (some items via the repair line). LLM numbers change slightly between runs.

**17. Why FastAPI?**
It is async, so the three strategies run in parallel with `asyncio.gather`; it validates request JSON with Pydantic; and it gives free API docs at `/api/docs`. It is also light.

**18. Why Groq and these models?**
Groq is very fast and has an OpenAI-compatible API with a free tier. gpt-oss-120b is a strong open-weight model for rewriting and judging; gpt-oss-20b is cheaper and fast for re-checks and test runs. Groq's free tier limits tokens per minute per model, so splitting work across two models gives more headroom. I set `reasoning_effort` to low to keep hidden reasoning tokens small.

**19. Why no LLM framework like LangChain?**
I only need a few chat calls. A small `httpx` client (`engine/groq_client.py`) is easier to explain and keeps dependencies to three packages: fastapi, httpx, tiktoken.

**20. How do you protect the Groq quota?**
Prompts are limited to 8,000 characters; LLM requests are rate-limited per IP with a sliding window (6 reductions and 4 output tests per 10 minutes); a short Groq per-minute limit is retried once after the wait Groq asks for; other errors become friendly messages. Trim has no limit because it costs nothing.

**21. How does the sliding-window rate limit work?**
For each IP I keep a queue of timestamps. On each request I remove timestamps older than 10 minutes; if the queue is already full, I refuse and say how long to wait; otherwise I add the current time (`engine/guard.py`).

**22. What are the limitations?**
The regex extractor can miss oddly written constraints or treat a harmless capitalised word as an entity. The stemmer is crude. LLM judges can be lenient (in one test the judge gave 9/10 even though one answer hinted at a refund the prompt forbids). The rate limit is in memory, so it resets on restart. The "Also keep" repair line is safe but not elegant.

**23. How did you test it?**
`tests/test_engine.py` has 8 pytest tests for the deterministic parts: real BPE count, trim removes politeness but keeps rules, duplicate removal, protected quotes and code, checklist extraction, catching a dropped number and a flipped negation, normalisation, and that the diff rebuilds both texts. LLM parts were tested by running all four examples and reading the outputs.

**24. How does the diff view work?**
Both texts are split into words, spaces and punctuation, and Python's `difflib.SequenceMatcher` finds the matching blocks. Removed pieces are shown struck through in red, added pieces underlined in green.

**25. What would you improve next?**
(a) Use a small NLI model or embeddings to check rules by meaning instead of word overlap. (b) Let the user tick which checklist items really matter. (c) Run the output test on several sample inputs and average the score. (d) Move the rate limit to Redis. (e) Learn new Trim rules from the phrases the LLM strategies remove most often.
