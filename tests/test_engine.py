"""Tests for the deterministic parts (no network, no API key needed). Run: pytest -q"""

from engine.constraints import extract, verify
from engine.rules import trim
from engine.strategies import diff_segments
from engine.text import is_negative, normalize
from engine.tokens import count_tokens


def test_token_count_is_real_bpe():
    assert count_tokens("hello world") == 2
    assert count_tokens("") == 0


def test_trim_removes_politeness_but_keeps_rules():
    out = trim("Hi there! Could you please write a haiku about rain? Never use the word wet. Thanks in advance!")["text"]
    assert "please" not in out.lower() and "thanks" not in out.lower()
    assert "Never use the word wet." in out
    assert out.startswith("Write a haiku about rain.")


def test_trim_drops_duplicate_sentence():
    out = trim("The tone should be warm and friendly. Use 3 bullets. The tone should be warm and friendly.")
    assert out["text"].count("warm and friendly") == 1
    assert out["rules_fired"]["duplicate sentence"] == 1


def test_trim_never_touches_quotes_or_code():
    out = trim('Do not say "please basically" and keep `in order to` as is.')["text"]
    assert '"please basically"' in out and "`in order to`" in out


def test_extract_finds_typed_constraints():
    items = extract('Write about "Mitti & Wick" in Jaipur. It must be under 150 words, in JSON. Never mention price.')
    kinds = {(i.type, i.key) for i in items}
    assert ("NUMBER", "150") in kinds
    assert ("ENTITY", "Mitti & Wick") in kinds
    assert ("ENTITY", "Jaipur") in kinds
    assert ("FORMAT", "JSON") in kinds
    assert any(i.type == "RULE" and i.negative for i in items)


def test_verify_catches_dropped_number_and_flipped_negation():
    items = extract("Never mention the price. Keep it under 150 words.")
    res = {r["text"]: r for r in verify(items, "Mention the price. Keep it short.")}
    assert res["150 words"]["status"] == "fail"
    assert res["Never mention the price."]["status"] == "fail"


def test_limits_are_not_negations_and_unicode_is_normalised():
    assert not is_negative("A title of no more than 8 words")
    assert is_negative("Do not use emojis")
    assert normalize("hand‑poured ₹1 499") == "hand-poured ₹1499"


def test_diff_segments_rebuild_both_texts():
    a, b = "please write a short poem", "write a poem"
    segs = diff_segments(a, b)
    assert "".join(s["text"] for s in segs if s["op"] != "ins") == a
    assert "".join(s["text"] for s in segs if s["op"] != "del") == b
