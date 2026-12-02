"""The faithfulness checklist.

Step 1 - EXTRACT (deterministic, regex based) the hard constraints of the original prompt
into typed items:
    NUMBER  - every number, with its unit ("150 words", "₹1,499", "3 bullets")
    ENTITY  - names, brand/product names, quoted text, `code`, URLs, emails, @handles
    FORMAT  - output-format words (JSON, markdown, table, bullet points, H2 ...)
    RULE    - sentences that carry an obligation (must, never, always, do not, only ...)

Step 2 - VERIFY each item against the reduced prompt:
    NUMBER / ENTITY / FORMAT : exact match after normalisation (pass or fail)
    RULE : lexical check = share of the rule's content-word stems found in the best
           matching reduced sentence, and the negation (polarity) must be the same.
           >= 0.7 coverage and same polarity -> pass. Anything else is "unsure" and can be
           sent to an LLM judge for a second opinion (see strategies.py).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .text import content_stems, is_negative, normalize, sentences_of

RULE_RE = re.compile(
    r"\b(must|mustn't|must not|never|always|do not|don't|does not|should|shouldn't|avoid|only|"
    r"required?|mandatory|ensure|exactly|at least|at most|no more than|no less than|maximum|"
    r"minimum|without|cannot|can't|strictly|forbidden|need to|has to|have to|limit)\b",
    re.IGNORECASE,
)

FORMAT_GROUPS: dict[str, list[str]] = {
    "JSON": [r"\bjson\b"],
    "Markdown": [r"\bmarkdown\b"],
    "HTML": [r"\bhtml\b"],
    "CSV": [r"\bcsv\b"],
    "YAML": [r"\bya?ml\b"],
    "XML": [r"\bxml\b"],
    "table": [r"\btables?\b", r"\btabular\b"],
    "bullet points": [r"\bbullet(?:s|ed| points?| list)?\b"],
    "numbered list": [r"\bnumbered (?:list|steps?)\b"],
    "heading": [r"\bheadings?\b", r"\bheaders?\b", r"\b[Hh][1-6]\b", r"<h[1-6]>"],
    "paragraph": [r"\bparagraphs?\b"],
    "code block": [r"\bcode blocks?\b", r"\bfenced code\b"],
    "plain text": [r"\bplain text\b"],
    "title case": [r"\btitle case\b"],
    "emoji": [r"\bemojis?\b"],
    "words limit": [r"\bwords?\b(?= ?(?:limit|max|maximum|long|or (?:less|fewer)))", r"\d+\s*words?\b"],
    "characters limit": [r"\d+\s*char(?:acter)?s?\b"],
    "sentences limit": [r"\d+\s*sentences?\b"],
    "type hints": [r"\btype hints?\b"],
    "docstring": [r"\bdocstrings?\b"],
    "unit tests": [r"\b(?:unit )?tests?\b"],
    "British English": [r"\bbritish english\b", r"\buk english\b"],
    "American English": [r"\b(?:american|us) english\b"],
    "Hinglish": [r"\bhinglish\b"],
    "Hindi": [r"\bhindi\b"],
}

NUMBER_WORDS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "fifteen": "15", "twenty": "20", "thirty": "30", "fifty": "50", "hundred": "100",
}

_UNITS = (r"%|words?|g|kg|ml|l|hours?|hrs?|minutes?|mins?|seconds?|secs?|days?|weeks?|months?|years?|"
          r"sentences?|bullets?|bullet points?|characters?|chars?|px|ms|items?|paragraphs?|tokens?|"
          r"business days|rupees|dollars|inr|usd")
_NUM_RE = re.compile(r"(?<![\w.])([$₹€£]\s?)?(\d[\d,]*(?:\.\d+)?)(\s?(?:" + _UNITS + r")\b|%)?", re.IGNORECASE)
_LIST_NUM_RE = re.compile(r"^\s*\d{1,2}[.)]\s")
_QUOTE_RE = re.compile(r"\"([^\"\n]{2,60})\"|“([^”\n]{2,60})”|`([^`\n]{1,60})`")
_URLISH_RE = re.compile(r"https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+|(?<!\w)[@#][A-Za-z_][\w]{1,30}")
_CAPS_RE = re.compile(r"\b(?:[A-Z][a-zA-Z0-9&'’-]*|[a-z]+[A-Z][\w]*)(?:\s+(?:[A-Z][a-zA-Z0-9&'’-]*|of|&|and)(?=\s+[A-Z]|\b))*")

# Capitalised words that are emphasis or grammar, not names.
_NOT_ENTITIES = {
    "I", "MUST", "NEVER", "ALWAYS", "NOT", "DO", "DON'T", "IMPORTANT", "NOTE", "ONLY", "NO", "YES",
    "AND", "OR", "THE", "A", "AN", "IF", "OK", "PLEASE", "ALL", "CAPS", "ALWAYS", "EVER", "NB",
    "You", "Your", "The", "This", "That", "These", "It", "We", "Our", "Do", "Don't", "Never",
    "Always", "Please", "Make", "Use", "Write", "Keep", "If", "When", "Each", "Every", "Also", "Only",
    "As", "In", "For", "Then", "After", "First", "Here", "My", "Is", "Are", "Be", "Thanks", "Hi", "Hello",
}


@dataclass
class Item:
    id: str
    type: str          # NUMBER | ENTITY | FORMAT | RULE
    text: str          # what the user sees
    key: str           # what we search for when verifying
    negative: bool = False


def canonical_rule(rule: str) -> str:
    """The rule with politeness/filler removed (same phrase table as TRIM). We compare
    this form, so dropping 'as I mentioned before' never counts as losing a rule."""
    from collections import Counter

    from .rules import trim_sentence
    return trim_sentence(rule, Counter()) or rule


def _clean_rule(s: str) -> str:
    s = re.sub(r"^\s*(?:[-*•+]|\d{1,2}[.)])\s+", "", s).strip()
    return s[:220]


def extract(prompt: str) -> list[Item]:
    items: list[Item] = []
    seen: set[tuple[str, str]] = set()

    def add(kind: str, text: str, key: str, negative: bool = False) -> None:
        k = (kind, key.lower())
        if key and k not in seen:
            seen.add(k)
            items.append(Item(f"{kind[0]}{len(items) + 1}", kind, text, key, negative))

    sentences = sentences_of(prompt)

    # RULE: sentences with an obligation word.
    for s in sentences:
        if RULE_RE.search(s) and len(s.split()) >= 3:
            rule = _clean_rule(s)
            add("RULE", rule, canonical_rule(rule), is_negative(rule))

    # NUMBER: numbers with their unit/currency (list markers like "1." are skipped).
    for s in sentences:
        body = _LIST_NUM_RE.sub("", s)
        for m in _NUM_RE.finditer(body):
            cur, num, unit = m.group(1) or "", m.group(2), (m.group(3) or "").strip()
            label = f"{cur}{num}{(' ' if unit and unit != '%' else '') + unit if unit else ''}"
            add("NUMBER", label.strip(), num.replace(",", ""))

    # ENTITY: quoted text / code / urls / handles.
    for m in _QUOTE_RE.finditer(prompt):
        q = next(g for g in m.groups() if g)
        add("ENTITY", q, q)
    for m in _URLISH_RE.finditer(prompt):
        add("ENTITY", m.group(0), m.group(0))

    # ENTITY: capitalised names that are not simply the first word of a sentence.
    caps_mid: set[str] = set()
    for s in sentences:
        body = re.sub(r"^\s*(?:[-*•+#]+|\d{1,2}[.)])\s*", "", s)
        for m in _CAPS_RE.finditer(body):
            name = m.group(0).strip(" -'’")
            parts = name.split()
            while parts and parts[0] in _NOT_ENTITIES:      # "As I" -> "", "Also Shopify" -> "Shopify"
                parts.pop(0)
            if not parts:
                continue
            if len(parts) < len(name.split()):
                name = " ".join(parts)
                if " " not in name and m.start() == 0:
                    continue
            if m.start() == 0 and " " not in name:
                continue                      # sentence-initial single word: probably not a name
            caps_mid.add(name)
    for name in sorted(caps_mid, key=lambda n: prompt.find(n)):
        first = name.split()[0]
        if name in _NOT_ENTITIES or first in _NOT_ENTITIES and " " not in name:
            continue
        if any(re.fullmatch(p, name, re.I) for g in FORMAT_GROUPS.values() for p in g):
            continue
        if len(name) < 2 or (name.isupper() and name in _NOT_ENTITIES):
            continue
        add("ENTITY", name, name)

    # FORMAT: output format keywords.
    for label, patterns in FORMAT_GROUPS.items():
        if any(re.search(p, prompt, re.I) for p in patterns):
            add("FORMAT", label, label)

    order = {"RULE": 0, "NUMBER": 1, "ENTITY": 2, "FORMAT": 3}
    items.sort(key=lambda it: order[it.type])
    for i, it in enumerate(items, 1):
        it.id = f"{it.type[0]}{i}"
    return items


# ----------------------------------------------------------------------------------- verify

def _numbers_in(text: str) -> set[str]:
    nums = {m.group(2).replace(",", "") for m in _NUM_RE.finditer(text)}
    for w in re.findall(r"[a-z]+", text.lower()):
        if w in NUMBER_WORDS:
            nums.add(NUMBER_WORDS[w])
    return nums


def rule_match(rule: str, negative: bool, reduced_sentences: list[str]) -> tuple[float, str, bool]:
    """Best lexical match of a rule in the reduced prompt: (coverage, sentence, polarity_ok)."""
    target = content_stems(rule)
    if not target:
        return 1.0, "", True
    best = (0.0, "", True)
    for s in reduced_sentences:
        cov = len(target & content_stems(s)) / len(target)
        if cov > best[0]:
            best = (cov, s, is_negative(s) == negative or not negative)
    return best


def verify(items: list[Item], reduced: str) -> list[dict]:
    """Deterministic check of every item. RULE items may come back as 'unsure'."""
    reduced = normalize(reduced)
    low = reduced.lower()
    nums = _numbers_in(reduced)
    red_sents = sentences_of(reduced)
    results: list[dict] = []
    for it in items:
        r = asdict(it) | {"status": "fail", "method": "exact", "evidence": "", "score": 0.0}
        if it.type == "NUMBER":
            if it.key in nums:
                r.update(status="pass", score=1.0)
        elif it.type == "ENTITY":
            if normalize(it.key).lower() in low:
                r.update(status="pass", score=1.0)
        elif it.type == "FORMAT":
            if any(re.search(p, reduced, re.I) for p in FORMAT_GROUPS[it.key]):
                r.update(status="pass", score=1.0)
        else:  # RULE
            cov, sent, pol_ok = rule_match(it.key, it.negative, red_sents)
            r.update(method="lexical", score=round(cov, 2), evidence=sent[:220])
            if not pol_ok and cov >= 0.5:
                r.update(status="fail", note="negation lost")
            elif cov >= 0.7:
                r.update(status="pass")
            else:
                r.update(status="unsure")
        results.append(r)
    return results


def summary(results: list[dict]) -> dict:
    total = len(results)
    passed = sum(r["status"] == "pass" for r in results)
    by_type: dict[str, list[int]] = {}
    for r in results:
        t = by_type.setdefault(r["type"], [0, 0])
        t[1] += 1
        t[0] += r["status"] == "pass"
    return {"passed": passed, "total": total, "score": round(passed / total, 3) if total else 1.0,
            "by_type": {k: {"passed": v[0], "total": v[1]} for k, v in by_type.items()}}
