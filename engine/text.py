"""Small text helpers shared by every strategy.

A prompt is parsed into a list of `Line`s. Each line keeps its list marker
(e.g. "- " or "2. ") separately from its sentences, so strategies can delete or
edit sentences and we can still rebuild a prompt with the same layout.
Code fences are kept as single untouchable lines.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# A short English stop-word list. These words carry grammar, not meaning.
STOPWORDS = set(
    """a an the and or but if then so of to in on at by for with from as is are was were be been being
    this that these those it its it's i me my we our you your he she they them their his her
    do does did have has had will would can could shall should may might must
    there here what which who whom whose when where why how all any each every some such
    than too also just very really into over under about above below up down out off
    again further once more most other same own only both few nor not no yes
    am being please kindly thank thanks us let lets make sure""".split()
)

NEGATORS = {
    "not", "no", "never", "don't", "dont", "do not", "doesn't", "cannot", "can't",
    "won't", "mustn't", "shouldn't", "avoid", "without", "forbidden", "none", "nothing",
    "neither", "nor", "exclude", "excluding", "don’t", "can’t", "won’t",
}

_WORD_RE = re.compile(r"[A-Za-z0-9₹$€£%]+(?:['’][a-z]+)?")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[\"'“(\[A-Z0-9*_`])")
_LIST_PREFIX_RE = re.compile(r"^(\s*(?:[-*•+]|\d{1,2}[.)]|[a-z][.)]|#{1,6})\s+)")


@dataclass
class Line:
    prefix: str = ""                      # list marker / heading marker, kept as-is
    sentences: list[str] = field(default_factory=list)
    is_code: bool = False                 # line inside a ``` fence: never edited
    is_blank: bool = False

    def render(self) -> str:
        if self.is_blank:
            return ""
        if self.is_code:
            return self.sentences[0] if self.sentences else ""
        body = " ".join(s for s in self.sentences if s.strip())
        return (self.prefix + body).rstrip() if body else ""


def parse(text: str) -> list[Line]:
    lines: list[Line] = []
    in_code = False
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.strip().startswith("```"):
            in_code = not in_code
            lines.append(Line(sentences=[raw.rstrip()], is_code=True))
            continue
        if in_code:
            lines.append(Line(sentences=[raw.rstrip()], is_code=True))
            continue
        if not raw.strip():
            lines.append(Line(is_blank=True))
            continue
        m = _LIST_PREFIX_RE.match(raw)
        prefix = m.group(1).lstrip() if m else ""
        body = raw[m.end():] if m else raw
        sentences = [s.strip() for s in _SENT_SPLIT_RE.split(body.strip()) if s.strip()]
        lines.append(Line(prefix=prefix, sentences=sentences))
    return lines


def render(lines: list[Line]) -> str:
    out: list[str] = []
    for ln in lines:
        txt = ln.render()
        if not txt and not ln.is_blank and not ln.is_code:
            continue                      # a line whose sentences were all removed
        if ln.is_blank and (not out or out[-1] == ""):
            continue                      # collapse runs of blank lines
        out.append(txt)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def sentences_of(text: str) -> list[str]:
    """Flat list of sentences (code lines count as one sentence each)."""
    result: list[str] = []
    for ln in parse(text):
        if ln.is_blank:
            continue
        if ln.is_code:
            result.extend(ln.sentences)
        else:
            result.extend((ln.prefix + s) if i == 0 else s for i, s in enumerate(ln.sentences))
    return result


_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")
_SPACES = dict.fromkeys(map(ord, "\u00a0\u202f\u2009\u2007"), " ")
_QUOTES = {ord("“"): '"', ord("”"): '"', ord("‘"): "'", ord("’"): "'"}


def normalize(text: str) -> str:
    """Make look-alike characters identical, so 'hand‑poured' (non-breaking hyphen)
    matches 'hand-poured' and '₹1 499' matches '₹1,499'."""
    text = unicodedata.normalize("NFKC", text).translate(_DASHES).translate(_SPACES).translate(_QUOTES)
    return re.sub(r"(?<=\d)[, ](?=\d{3}\b)", "", text)


def words(text: str) -> list[str]:
    return [w.lower().replace("’", "'") for w in _WORD_RE.findall(text)]


def stem(word: str) -> str:
    """Very crude stemmer: strip a common suffix, then keep the first 6 letters.
    'descriptions' and 'describe' both become 'descri'. Good enough for overlap checks."""
    w = word.lower()
    for suf in ("ing", "ed", "es", "ly", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    return w[:6]


def content_stems(text: str) -> set[str]:
    return {stem(w) for w in words(text) if w not in STOPWORDS and len(w) > 1}


_LIMIT_RE = re.compile(r"\b(?:no|not) (?:more|less|longer|shorter|fewer|greater) than\b")


def is_negative(text: str) -> bool:
    """True if the sentence forbids something. 'no more than 8' is a limit, not a ban."""
    low = " " + _LIMIT_RE.sub("", normalize(text).lower()) + " "
    return any(re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", low) for n in NEGATORS)


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)
