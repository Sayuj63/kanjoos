"""Strategy 1: TRIM (rule-based, no LLM, fully deterministic).

Four passes:
  1. Mask protected spans (inline code, quoted text, URLs) so no rule touches them.
  2. Apply a table of phrase rules: delete politeness/filler, shorten wordy phrases.
  3. Drop sentences that repeat an earlier sentence (word-set Jaccard >= 0.8).
  4. Clean up: whitespace, decorative lines, markdown bold, stray punctuation.

Every rule is a (pattern, replacement, label) triple, so the UI can show which
rule fired and how many times. Same input always gives the same output.
"""

from __future__ import annotations

import re
from collections import Counter

from .text import content_stems, jaccard, parse, render

# (regex, replacement, label). Applied in order, case-insensitive, per sentence.
PHRASE_RULES: list[tuple[str, str, str]] = [
    # --- greetings and sign-offs -------------------------------------------
    (r"^(?:hi|hello|hey|dear)\b(?: there)?(?: (?:chatgpt|claude|gpt|assistant|ai|team))?[,!.:]?\s*", "", "greeting"),
    (r"\bi hope (?:you(?:'re| are)|this finds you) (?:doing )?well\b[.!,]?\s*", "", "greeting"),
    (r"\b(?:thank you|thanks)(?: so much| very much| a lot)?(?: in advance)?(?: for your help)?[.!]*\s*", "", "sign-off"),
    (r"\bi (?:really )?appreciate (?:it|your help)[.!]*\s*", "", "sign-off"),
    # --- politeness wrappers -------------------------------------------------
    (r"\bit would be (?:great|nice|helpful|awesome|amazing|ideal) if you could\s+", "", "politeness"),
    (r"\b(?:i would like|i'd like|i want|i need) you to\s+", "", "politeness"),
    (r"\bi was wondering if you could\s+", "", "politeness"),
    (r"\b(?:could|can|would|will) you (?:please |kindly )?(?:help me )?(?=\w)", "", "politeness"),
    (r",?\s*\b(?:please|kindly)\b,?\s*", " ", "politeness"),
    (r"\bfeel free to\b", "you may", "politeness"),
    # --- meta-talk that adds no instruction ----------------------------------
    (r"\b(?:it is|it's) (?:very |really |extremely )?important (?:to note |to remember )?that\s+", "", "meta-talk"),
    (r"\b(?:please )?(?:note|keep in mind|remember|bear in mind) that\s+", "", "meta-talk"),
    (r"\bas (?:i )?(?:previously |already )?mentioned(?: (?:before|earlier|above))?,?\s*", "", "meta-talk"),
    (r"\bin other words,?\s*", "", "meta-talk"),
    (r"\bto be honest,?\s*", "", "meta-talk"),
    (r"\b(?:basically|actually|literally|honestly|essentially),?\s+", "", "filler word"),
    (r"\b(?:kind of|sort of)\s+", "", "filler word"),
    # --- wordy phrase -> short phrase ----------------------------------------
    (r"\bin order to\b", "to", "wordy phrase"),
    (r"\bdue to the fact that\b", "because", "wordy phrase"),
    (r"\bfor the purpose of\b", "for", "wordy phrase"),
    (r"\bat this (?:point|moment) in time\b", "now", "wordy phrase"),
    (r"\bin the event that\b", "if", "wordy phrase"),
    (r"\bwith (?:regard|regards|respect) to\b", "about", "wordy phrase"),
    (r"\bin relation to\b", "about", "wordy phrase"),
    (r"\b(?:a large number of|a lot of|lots of)\b", "many", "wordy phrase"),
    (r"\b(?:is|are) able to\b", "can", "wordy phrase"),
    (r"\bha(?:s|ve) the ability to\b", "can", "wordy phrase"),
    (r"\bmake sure that\b", "ensure", "wordy phrase"),
    (r"\bmake sure (?:you |to )", "", "wordy phrase"),
    (r"\bmake sure\b", "ensure", "wordy phrase"),
    (r"\bin addition to this,?\s*|\badditionally,?\s*|\bfurthermore,?\s*|\bmoreover,?\s*", "", "connector"),
    (r"\bat the end of the day,?\s*", "", "filler word"),
    (r"\bthe reason (?:why )?is (?:because|that)\b", "because", "wordy phrase"),
    (r"\beach and every\b", "every", "wordy phrase"),
    (r"\bfirst and foremost,?\s*", "first, ", "wordy phrase"),
    (r"!{2,}", "!", "punctuation"),
]
_COMPILED = [(re.compile(p, re.IGNORECASE), r, label) for p, r, label in PHRASE_RULES]

# Spans no rule may touch: `inline code`, "quoted text", URLs, emails.
_PROTECT_RE = re.compile(r"`[^`]+`|\"[^\"]{1,200}\"|“[^”]{1,200}”|https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+")
_CAN_YOU_RE = re.compile(r"\b(?:could|can|would|will) you\b", re.I)
_DECOR_LINE_RE = re.compile(r"^\s*[-=*_~#]{3,}\s*$")


def _mask(s: str) -> tuple[str, list[str]]:
    saved: list[str] = []

    def keep(m: re.Match) -> str:
        saved.append(m.group(0))
        return f"\x00{len(saved) - 1}\x00"

    return _PROTECT_RE.sub(keep, s), saved


def _unmask(s: str, saved: list[str]) -> str:
    return re.sub(r"\x00(\d+)\x00", lambda m: saved[int(m.group(1))], s)


def _tidy(s: str) -> str:
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)          # **bold** -> bold (saves 2 tokens each)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"([,;:])\1+", r"\1", s)
    s = re.sub(r"^[\s,;:.]+", "", s)
    s = s.strip()
    if s and s[0].islower() and not s.startswith("\x00"):
        s = s[0].upper() + s[1:]
    return s


def trim_sentence(sentence: str, hits: Counter) -> str:
    masked, saved = _mask(sentence)
    was_question = masked.rstrip().endswith("?")
    asked = bool(_CAN_YOU_RE.search(masked))
    for rx, repl, label in _COMPILED:
        masked, n = rx.subn(repl, masked)
        if n:
            hits[label] += n
    # "Can you write X?" became "write X?" -> it is now an instruction, so end with "."
    if was_question and asked:
        masked = masked.rstrip(" ?") + "."
    out = _tidy(_unmask(masked, saved))
    # A sentence reduced to punctuation only is removed.
    return "" if not re.search(r"[A-Za-z0-9]", out) else out


def trim(text: str) -> dict:
    """Run the TRIM strategy. Returns the reduced text and which rules fired."""
    hits: Counter = Counter()
    lines = parse(text)
    seen: list[set[str]] = []
    for ln in lines:
        if ln.is_code or ln.is_blank:
            continue
        if not ln.sentences or all(_DECOR_LINE_RE.match(s) for s in ln.sentences):
            if ln.sentences:
                hits["decorative line"] += 1
            ln.sentences = []
            continue
        kept: list[str] = []
        for s in ln.sentences:
            t = trim_sentence(s, hits)
            if not t:
                continue
            stems = content_stems(t)
            if len(stems) >= 3 and any(jaccard(stems, prev) >= 0.8 for prev in seen):
                hits["duplicate sentence"] += 1
                continue
            seen.append(stems)
            kept.append(t)
        ln.sentences = kept
    return {"text": render(lines), "rules_fired": dict(hits.most_common())}

