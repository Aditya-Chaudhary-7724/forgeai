"""Deterministic text helpers shared by eval validation, judging and retrieval."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

STOPWORDS = frozenset(
    """a an the of to in on for and or is are was were be been by with at as from that this these those
    it its into than then there their they them which who whom what when where how why can could should would
    may might must will shall do does did not no yes if per any all each your you our we i me my he she his her
    about over under up down out so such also only just more most other some""".split()
)

_NUM_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[.\-/][a-z0-9]+)*")
_SENT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])|\n+")


def normalize(text: str) -> str:
    t = text.lower()
    t = _NUM_COMMA_RE.sub("", t)  # 1,200 -> 1200
    t = re.sub(r"(\d+\.\d*?[1-9])0+\b", r"\1", t)  # 1261.50 -> 1261.5
    t = re.sub(r"(\d)\.0+\b", r"\1", t)  # 12.00 -> 12
    t = re.sub(r"[$€£₹]", " ", t)
    t = re.sub(r"[^a-z0-9.\-/% ]+", " ", t)
    t = re.sub(r"(?<![0-9])\.|\.(?![0-9])", " ", t)  # drop periods that aren't decimal points
    return re.sub(r"\s+", " ", t).strip()


def tokens(text: str, drop_stopwords: bool = False) -> list[str]:
    toks = _TOKEN_RE.findall(normalize(text))
    if drop_stopwords:
        toks = [t for t in toks if t not in STOPWORDS]
    return toks


def sentences(text: str) -> list[str]:
    parts = [p.strip(" -*•\t") for p in _SENT_RE.split(text or "")]
    return [p for p in parts if len(p) > 2]


def stem(t: str) -> str:
    """Tiny suffix stripper (declaring/declare, gifts/gift). Numbers are left untouched."""
    if any(ch.isdigit() for ch in t) or len(t) <= 4:
        return t
    for suf in ("ings", "ing", "ied", "ies", "ed", "es", "s", "e"):
        if t.endswith(suf) and len(t) - len(suf) >= 3:
            return t[: -len(suf)]
    return t


def token_containment(needle: str, haystack: str) -> float:
    """Fraction of the needle's content tokens present (after light stemming) in the haystack."""
    n = [t for t in tokens(needle, drop_stopwords=True) if len(t) > 1 or t.isdigit()] or tokens(needle)  # drop "s" of "today's"
    if not n:
        return 0.0
    h = {stem(t) for t in tokens(haystack)}
    return sum(1 for t in n if stem(t) in h) / len(n)


def best_window_ratio(needle: str, haystack: str) -> float:
    """Best SequenceMatcher ratio of the needle against same-length windows of the haystack."""
    a = normalize(needle)
    b = normalize(haystack)
    if not a or not b:
        return 0.0
    if a in b:
        return 1.0
    if len(b) <= len(a):
        return SequenceMatcher(None, a, b).ratio()
    step = max(1, len(a) // 4)
    best = 0.0
    for i in range(0, len(b) - len(a) + 1, step):
        r = SequenceMatcher(None, a, b[i : i + len(a)]).ratio()
        if r > best:
            best = r
            if best >= 0.99:
                break
    return best


def fuzzy_contains(needle: str, haystack: str, threshold: float = 0.8) -> bool:
    """Robust 'is this fact stated in that text' check.

    Numbers are treated strictly: every number in the needle must appear in the
    haystack (a hallucinated figure must never fuzzy-match a real one).
    """
    nums = re.findall(r"\d+(?:\.\d+)?", normalize(needle))
    if nums:
        hay_nums = set(re.findall(r"\d+(?:\.\d+)?", normalize(haystack)))
        if not all(n in hay_nums for n in nums):
            return False
    return max(token_containment(needle, haystack), best_window_ratio(needle, haystack)) >= threshold


def slugify(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:max_len].strip("-") or "run"
