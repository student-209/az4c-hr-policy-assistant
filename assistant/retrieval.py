"""Finds the sections that are most likely to answer a question.

Three scorers (compared in RESEARCH.md):
  - BM25 on stemmed words (title words count extra)      -> good for numbers and exact policy names
  - character 3-gram cosine similarity                    -> survives typos and word-form changes
  - hybrid: a weighted mix of both (the one the assistant uses)
"""
from __future__ import annotations

import math
import re
from collections import Counter

from .chunking import Section
from .textutil import DEATH_WORDS, FAMILY, SYNONYMS, content_tokens, stem, tokenize

UNKNOWN_BOOST = 1.5  # a word the handbook never uses (gym, sabbatical...) says more than a common one
SYN_CREDIT = 0.7     # a concept found only through a synonym counts a bit less than the exact word
TITLE_BOOST = 3      # a title word counts like this many body words
K1, B = 1.4, 0.6     # usual BM25 settings, lower B because sections have different lengths on purpose


def char_ngrams(text: str, n: int = 3) -> Counter:
    s = " " + " ".join(tokenize(text)) + " "
    return Counter(s[i:i + n] for i in range(len(s) - n + 1))


def _cosine(a: Counter, b: Counter) -> float:
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na, nb = math.sqrt(sum(v * v for v in a.values())), math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


class Index:
    """Searchable index over the sections that may be used as answers (Appendix A is left out)."""

    def __init__(self, sections: list[Section], abbreviations: dict[str, str] | None = None, ignore: str = ""):
        self.ignore = set(tokenize(ignore))     # e.g. the company name: it says nothing about the topic
        self.sections = [s for s in sections if not s.superseded]
        self.abbreviations = abbreviations or {}
        self.docs = [Counter(tokenize(s.chapter + " " + s.title) * TITLE_BOOST + s.tokens) for s in self.sections]
        self.sets = [set(s.tokens) for s in self.sections]
        self.title_sets = [set(tokenize(s.chapter + " " + s.title)) for s in self.sections]
        self.avg_len = sum(sum(d.values()) for d in self.docs) / max(1, len(self.docs))
        self.df = Counter(t for st in self.sets for t in st)
        self.n = len(self.sections)
        self.vocab = sorted(self.df)
        self.grams = [char_ngrams(s.chapter + " " + s.title + " " + s.title + " " + s.body) for s in self.sections]

    # ---- word statistics -------------------------------------------------------------------
    def idf(self, token: str) -> float:
        df = self.df.get(token, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    # ---- query preparation -----------------------------------------------------------------
    def prepare(self, question: str) -> list[list[str]]:
        """The question as 'concept groups': each group is [the word, its synonyms...] (all stemmed).
        A group counts as matched when any word in it is found. Typos are fixed against the vocabulary."""
        import difflib
        text = question
        for ab, full in self.abbreviations.items():                      # 'EL' -> 'earned leave (EL)'
            if len(ab) > 1:
                text = _replace_word(text, ab, f"{full} {ab}")
        groups = []
        dying = any(t in DEATH_WORDS or stem(t) in {stem(w) for w in DEATH_WORDS} for t in tokenize(text))
        for tok in content_tokens(text):
            if tok in self.ignore or re.fullmatch(r"\d+(\.\d+)?", tok) or (dying and tok in {stem(w) for w in FAMILY}):
                continue          # numbers in a question are claims, not topics
            has_synonym = tok in {stem(w) for w in SYNONYMS}
            if tok not in self.df and not has_synonym and len(tok) > 5:
                # typo repair: only one-letter slips ("paternty"), never a different word ("relocation" != "location")
                close = [w for w in difflib.get_close_matches(tok, self.vocab, n=3, cutoff=0.88)
                         if w[0] == tok[0] and abs(len(w) - len(tok)) <= 1]
                tok = close[0] if close else tok
            group = [tok]
            raw_forms = {tok} | {w for w in SYNONYMS if stem(w) == tok}
            for w in raw_forms:
                group += [stem(x) for x in SYNONYMS.get(w, [])
                          if not (dying and x in ("maternity", "paternity"))]
            groups.append(list(dict.fromkeys(group)))
        return groups

    def group_idf(self, group: list[str]) -> float:
        """How informative a concept is: the best idf of its words (an unknown word gets the highest idf)."""
        known = any(t in self.df for t in group)
        return max(self.idf(t) for t in group) * (1.0 if known else UNKNOWN_BOOST)

    # ---- scorers -----------------------------------------------------------------------------
    def bm25(self, groups: list[list[str]]) -> list[float]:
        scores = []
        for k, doc in enumerate(self.docs):
            length, score = sum(doc.values()), 0.0
            for g in groups:
                tf = max(doc.get(t, 0) for t in g)
                if tf:
                    idf = self.group_idf(g)
                    score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / self.avg_len))
            scores.append(score + self.phrase_bonus(groups, k))
        return scores

    def phrase_bonus(self, groups: list[list[str]], k: int) -> float:
        """Two neighbouring question words that BOTH sit in a section's title or chapter title ("work ... home" in
        "Hybrid work and working from home") say what the section is about: a bonus on top of BM25."""
        bonus = 0.0
        for g1, g2 in zip(groups, groups[1:]):
            if g1[0] in self.title_sets[k] and g2[0] in self.title_sets[k]:
                bonus += 1.5 * (self.idf(g1[0]) + self.idf(g2[0]))
        return bonus

    def char_sim(self, question: str) -> list[float]:
        q = char_ngrams(" ".join(t for g in self.prepare(question) for t in g[:1]) or question)
        return [_cosine(q, g) for g in self.grams]

    def hybrid(self, question: str, groups: list[list[str]] | None = None, w_bm25: float = 0.75) -> list[float]:
        groups = groups if groups is not None else self.prepare(question)
        a, b = self.bm25(groups), self.char_sim(question)
        a_max, b_max = max(a) or 1.0, max(b) or 1.0
        return [w_bm25 * x / a_max + (1 - w_bm25) * y / b_max for x, y in zip(a, b)]

    def rank(self, scores: list[float]) -> list[int]:
        return sorted(range(self.n), key=lambda i: -scores[i])

    # ---- coverage: how much of the question does a section explain? -------------------------------
    def coverage(self, groups: list[list[str]], i: int) -> float:
        """Share (by informativeness) of the question's concepts found in section i. 1.0 = all of them."""
        total = sum(self.group_idf(g) for g in groups)
        if not total:
            return 0.0
        found = 0.0
        for g in groups:
            if g[0] in self.sets[i]:
                found += self.group_idf(g)
            elif any(t in self.sets[i] for t in g[1:]):
                found += SYN_CREDIT * self.group_idf(g)
        return found / total


def _replace_word(text: str, word: str, new: str) -> str:
    import re
    return re.sub(rf"\b{re.escape(word)}\b", new, text, flags=re.I)
