"""Pulls the sentences (or table rows, or steps) that answer the question out of one section."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .retrieval import Index
from .textutil import has_quantity, tokenize

NUMERIC_Q = re.compile(
    r"\b(how\s+(many|much|long|soon|early|late|often|old|far)|what\s+(is|are|'s)\s+(the\s+)?"
    r"(limit|cap|amount|rate|allowance|cost|price|sum|notice|period|percentage|age|bonus|maximum|minimum|number|"
    r"duration|deadline|fee|cover|value|worth)|by\s+when|within\s+how|up\s*to\s+(what|how)|how\s+many)\b", re.I)
HOWTO_Q = re.compile(r"^\s*(how\s+(do|can|should|would)\s+(i|we|you)|how\s+to|what\s+(are\s+the\s+)?steps|what\s+is\s+the\s+process|"
                     r"where\s+do\s+i|what\s+should\s+i\s+do)", re.I)
QUANTITY_Q = re.compile(r"\b(how\s+(many|much)|what\s+(percentage|amount|fee|rate|limit|cost)|how\s+long|percent(age)?)\b", re.I)
DATE_Q = re.compile(r"\b(by\s+when|by\s+which\s+date|which\s+date|what\s+date|until\s+when|deadline)\b", re.I)
MONTH = re.compile(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9₹])")
MAX_CHARS = 700


@dataclass
class Unit:
    text: str               # what we show to the employee
    match: str              # what we match the question against (adds table headers / list intro)
    kind: str               # sentence | row | item | steps | example
    order: int = 0
    cells: str = ""         # for table rows: the values only (a hit on a value says more than a hit on a header)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("**", "")).strip()


def _table_units(lines: list[str]) -> list[tuple[str, str]]:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    header, body = rows[0], [r for r in rows[2:] if len(r) == len(rows[0])]
    out = []
    for r in body:
        shown = "; ".join(f"{h}: {v}" for h, v in zip(header, r))
        out.append((shown, shown))
    return out


def _cells_only(shown: str) -> str:
    """'Grade: G2; Who: Senior associates' -> 'G2 Senior associates'."""
    return " ".join(part.split(": ", 1)[-1] for part in shown.split("; "))


def split_units(body: str) -> list[Unit]:
    """Cut a section body into answer-sized units (sentences, table rows, list items, numbered steps)."""
    units: list[Unit] = []
    blocks = [b for b in re.split(r"\n\s*\n", body) if b.strip()]
    intro = ""
    for block in blocks:
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if lines[0].lstrip().startswith("|"):
            for shown, match in _table_units(lines):
                units.append(Unit(shown, f"{intro} {match}", "row", cells=shown.split(": ", 1)[-1] if False else _cells_only(shown)))
        elif re.match(r"^\s*\d+\.\s", lines[0]):
            steps = " ".join(_clean(ln) for ln in lines)
            units.append(Unit(f"{intro} {steps}".strip(), f"{intro} {steps}", "steps"))
        elif re.match(r"^\s*[-*]\s", lines[0]):
            for ln in lines:
                item = _clean(re.sub(r"^\s*[-*]\s*", "", ln))
                units.append(Unit(item, f"{intro} {item}", "item"))
        else:
            text = _clean(block)
            kind = "example" if text.lower().startswith("example") else "sentence"
            for sent in SENTENCE_END.split(text):
                units.append(Unit(sent, sent, kind))
        intro = _clean(lines[0]) if lines[0].rstrip().endswith(":") and len(lines) == 1 else ""
    for i, u in enumerate(units):
        u.order = i
    return units


def score_unit(u: Unit, groups: list[list[str]], index: Index, question: str) -> float:
    toks, cell_toks = set(tokenize(u.match)), set(tokenize(u.cells))
    score = sum(index.group_idf(g) * (2.0 if any(t in cell_toks for t in g) else 1.0)
                for g in groups if any(t in toks for t in g))
    if NUMERIC_Q.search(question) and re.search(r"\d", u.text):
        score *= 1.25
    if DATE_Q.search(question) and re.search(r"\d", u.text):
        score *= 1.5
    if HOWTO_Q.search(question):
        score *= 1.6 if u.kind == "steps" else 0.8
    elif u.kind == "steps":
        score *= 0.7
    if u.kind == "example" and "example" not in question.lower():
        score *= 0.6
    return score


def best_units(body: str, groups: list[list[str]], index: Index, question: str,
               max_units: int = 3, relative: float = 0.85) -> list[Unit]:
    """The best unit plus any other unit that is almost as good, in the order of the handbook."""
    units = split_units(body)
    scored = sorted(((score_unit(u, groups, index, question), u) for u in units), key=lambda x: (-x[0], x[1].order))
    if not scored or scored[0][0] <= 0:
        return []
    if QUANTITY_Q.search(question):
        # a question about "how many / how much" needs a number in the answer; if the section never gives one,
        # the handbook does not answer it (e.g. "what percentage is the variable pay?")
        before = scored[0][0]
        scored = [(sc, u) for sc, u in scored if has_quantity(u.text)]
        if not scored or scored[0][0] < 0.5 * before:    # a number in an unrelated sentence is not an answer
            return []
    top = scored[0][0]
    chosen = [u for s, u in scored[:max_units] if s >= relative * top]
    return sorted(chosen, key=lambda u: u.order)


def render(units: list[Unit], limit: int = MAX_CHARS) -> str:
    """Join units into one short answer (never longer than `limit` characters, cut at a unit boundary)."""
    out = ""
    for u in units:
        piece = u.text if u.text.endswith((".", "!", "?", ":")) else u.text + "."
        if out and len(out) + len(piece) + 1 > limit:
            break
        out = f"{out} {piece}".strip()
    return out[:limit - 1].rstrip() + "…" if len(out) > limit else out
