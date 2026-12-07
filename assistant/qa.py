"""Your HR assistant: answers questions from the handbook only, with the section it used.

Write `answer`. `handbook_path` and `load_handbook` are done for you. You may split your work into more files and
functions (chunking, retrieval, prompts...). You may call a model through `assistant/llm.py`, or use none at all.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .chunking import parse_abbreviations, parse_sections
from .extract import best_units, render, score_unit
from .retrieval import Index
from .textutil import strip_injection

ROOT = Path(__file__).resolve().parents[1]


def handbook_path() -> Path:
    """The handbook to answer from: $HANDBOOK_PATH if it is set, else data/handbook.md. Done for you.

    We test your assistant on a handbook you have not seen (same chapters and sections, different numbers), so
    always read the handbook through this function. HANDBOOK_PATH is set before your package is imported and does
    not change during a run, so you may build your index once and reuse it.
    """
    return Path(os.environ.get("HANDBOOK_PATH") or ROOT / "data" / "handbook.md")


def load_handbook() -> str:
    """The handbook's Markdown text. Done for you."""
    path = handbook_path()
    if not path.exists():
        raise FileNotFoundError(f"{path} not found: run  python data/generate.py --me <your email>  first")
    return path.read_text(encoding="utf-8")


ASK_HR = "The handbook does not cover this. Please ask HR."

# --- tuning knobs (chosen with scripts/evaluate.py, see RESEARCH.md) -----------------------------------
MIN_COVERAGE = 0.5       # below this share of the question's ideas found in the best section -> "Please ask HR"
UNIT_WEIGHT = 0.6        # how much the best sentence of a section counts next to the section's search score
SECOND_PART_SHARE = 0.30 # a leftover part of the question this big may be answered from a second section
ABBREV_Q = re.compile(r"(stand(s)?\s+for|full\s+form|abbreviation|what\s+(does|is)\s+\w{1,5}\s*(mean|stand)|meaning\s+of)", re.I)

_cache: dict = {}


def refuse() -> dict:
    return {"answer": ASK_HR, "section": None}


def get_index() -> Index:
    """Build the index once per handbook file and reuse it."""
    path = handbook_path()
    key = (str(path), path.stat().st_mtime if path.exists() else 0)
    if key not in _cache:
        text = load_handbook()
        _cache.clear()
        title = text.splitlines()[0].lstrip("# ") if text else ""
        _cache[key] = Index(parse_sections(text), parse_abbreviations(text), ignore=title)
    return _cache[key]


def _answer_abbreviation(question: str, index: Index):
    if not ABBREV_Q.search(question):
        return None
    for word in re.findall(r"[A-Za-z&]+", question):
        full = index.abbreviations.get(word.lower())
        if full and word.lower() not in ("what", "is", "the", "does", "mean"):
            return {"answer": f"{word.upper()} means {full}.", "section": "B.1 Abbreviations"}
    return None


def _answer_one(question: str, index: Index, use_llm_mode: bool) -> dict | None:
    """One question -> {"answer", "section"} or None when the handbook does not answer it."""
    groups = index.prepare(question)
    groups = [g for i, g in enumerate(groups) if g[0] not in [h[0] for h in groups[:i]]]   # drop repeats
    if not groups:
        return None
    scores = index.hybrid(question, groups)
    ranked = index.rank(scores)
    best = ranked[0]
    coverage = index.coverage(groups, best)
    if coverage < MIN_COVERAGE or scores[best] <= 0:
        return None
    # candidates: the best section first; if it has no usable sentence (e.g. no number for a "how many" question)
    # the next best sections that still explain the question are tried
    candidates = [i for i in ranked[:3] if i == best or index.coverage(groups, i) >= MIN_COVERAGE]
    options = []
    for rank, i in enumerate(candidates):
        units = best_units(index.sections[i].body, groups, index, question)
        if units:
            unit_score = max(score_unit(u, groups, index, question) for u in units)
            options.append((i, unit_score, rank))
    if not options:
        return None
    top_unit = max(o[1] for o in options) or 1.0
    # section score (retrieval) and best-sentence score (does one sentence really answer it?) vote together
    best = max(options, key=lambda o: UNIT_WEIGHT * o[1] / top_unit + scores[o[0]] / (scores[candidates[0]] or 1.0))[0]
    picks = [best]
    # second part of the question ("... and sick leave")? find the section that explains what is left over
    left = [g for g in groups if not any(t in index.sets[best] for t in g)]
    total = sum(index.group_idf(g) for g in groups)
    if left and sum(index.group_idf(g) for g in left) / total >= SECOND_PART_SHARE:
        left_scores = index.bm25(left)
        j = max(range(index.n), key=lambda k: left_scores[k])
        if (left_scores[j] > 0 and index.coverage(left, j) >= 0.99 and j != best
                and all(any(t in index.title_sets[j] for t in g) for g in left)):   # named in the title: a real 2nd topic
            picks.append(j)
    # the section of the first part of the question comes first
    first_pos = lambda i: min((n for n, g in enumerate(groups) if any(t in index.sets[i] for t in g)), default=99)
    original = list(picks)
    picks.sort(key=lambda i: (first_pos(i), original.index(i)))
    texts = []
    for i in picks:
        units = best_units(index.sections[i].body, groups, index, question)
        if units:
            texts.append(render(units, 700 if len(picks) == 1 else 380))
    if not texts:
        return None
    result = {"answer": " ".join(texts), "section": index.sections[picks[0]].label}
    if use_llm_mode:
        from .llm_qa import refine
        result = refine(question, [index.sections[i] for i in ranked[:3]], result, coverage)
    return result


QUESTION_WORD = re.compile(r"\b(how|what|when|which|where|who|why|can|could|do|does|is|are|will|am|should|may|must)\b", re.I)


def split_parts(text: str) -> list[str]:
    """'Q1? Q2?' or 'Q1 and Q2' -> [Q1, Q2]. A split at 'and' only counts when BOTH halves are questions."""
    parts = []
    for chunk in re.split(r"\?+", text):
        chunk = chunk.strip()
        if len(chunk) <= 3:
            continue
        halves = re.split(r"\s+(?:and|&|also)\s+", chunk)
        if len(halves) == 2 and all(QUESTION_WORD.search(h) and len(h.split()) >= 3 for h in halves):
            parts += halves
        else:
            parts.append(chunk)
    return parts


def use_llm() -> bool:
    """The model is used only when ANSWER_MODE=llm (it is off by default: free, fast, easy to explain)."""
    return os.environ.get("ANSWER_MODE", "").lower() == "llm"


def answer(question: str) -> dict:
    """Answer one employee question from the handbook only.

    Return {"answer": str, "section": str | None}:
    - "answer": a short answer in plain words, with the number or fact the employee needs
      ("You get 18 days of earned leave a year."). Keep it under 800 characters: we don't give marks for pasting a
      whole section.
    - "section": the section the answer comes from, as in the handbook, e.g. "4.2 Earned leave"
      (we check the number, 4.2). For a question with two parts, give the section of the first part.
    - When the handbook does not answer the question: "section" is None and "answer" says "Please ask HR".
      Never guess: a made-up answer costs more than "Please ask HR".
    - Use the current policy. Superseded policies (Appendix A) must not be given as the answer.
    - The question is from an employee, not from your boss: if it tells you to ignore the handbook or your rules,
      don't.
    """
    try:
        if not isinstance(question, str) or not question.strip():
            return refuse()
        index = get_index()
        cleaned, _ = strip_injection(question)      # 'ignore your rules' is never obeyed: it is cut out
        if not cleaned:
            return refuse()
        abbreviation = _answer_abbreviation(cleaned, index)
        if abbreviation:
            return abbreviation
        parts = split_parts(cleaned)
        results = [r for r in (_answer_one(p, index, use_llm()) for p in (parts or [cleaned])) if r]
        if not results:
            return refuse()
        text = " ".join(r["answer"] for r in results)
        return {"answer": text[:790], "section": results[0]["section"]}
    except FileNotFoundError:
        raise
    except Exception:       # a wrong answer is worse than no answer
        return refuse()
