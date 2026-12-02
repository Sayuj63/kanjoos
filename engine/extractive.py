"""Strategy 3, step 2: constraint-anchored sentence pruning (no LLM).

Every sentence of the (already trimmed) prompt is put in one of two groups:
  ANCHORED - it contains a checklist item (a rule, number, name or format word),
             or it is a heading / list item. These are never dropped.
  FREE     - everything else (background, motivation, repeated context).

A FREE sentence is scored:
    importance = novelty x density
    novelty = 1 - (highest word-overlap with any other kept sentence)  -> is it new info?
    density = share of words that are content words (not stop-words)    -> is it padded?
FREE sentences scoring below DROP_BELOW are removed.
"""

from __future__ import annotations

from .constraints import Item
from .text import content_stems, jaccard, parse, render, words, STOPWORDS

DROP_BELOW = 0.30


def _is_anchored(sentence: str, items: list[Item]) -> bool:
    low = sentence.lower()
    stems = content_stems(sentence)
    for it in items:
        if it.type == "RULE":
            k = content_stems(it.key)
            if k and len(k & stems) / len(k) >= 0.7:
                return True
        elif it.type == "NUMBER":
            if it.key in low.replace(",", ""):
                return True
        elif it.key.lower() in low:
            return True
    return False


def prune(text: str, items: list[Item]) -> dict:
    lines = parse(text)
    all_sents = [s for ln in lines if not (ln.is_code or ln.is_blank) for s in ln.sentences]
    stems_of = {s: content_stems(s) for s in all_sents}
    dropped: list[dict] = []
    for ln in lines:
        if ln.is_code or ln.is_blank or ln.prefix:          # list items / headings: keep
            continue
        kept = []
        for s in ln.sentences:
            if _is_anchored(s, items):
                kept.append(s)
                continue
            ws = words(s)
            density = sum(w not in STOPWORDS for w in ws) / max(len(ws), 1)
            others = [stems_of[o] for o in all_sents if o is not s]
            novelty = 1 - max((jaccard(stems_of[s], o) for o in others), default=0.0)
            importance = round(novelty * density, 2)
            if importance < DROP_BELOW:
                dropped.append({"sentence": s, "importance": importance})
                all_sents.remove(s)
            else:
                kept.append(s)
        ln.sentences = kept
    return {"text": render(lines), "dropped": dropped}
