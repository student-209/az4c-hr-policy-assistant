"""Splits the handbook into sections (one chunk per numbered ### heading)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .textutil import tokenize

HEADING = re.compile(r"^###\s+((?:[A-Z]\.\d+|\d+\.\d+))\s+(.+?)\s*$", re.M)
CHAPTER = re.compile(r"^##\s+(?:\d+\.\s+)?(.+?)\s*$", re.M)
ABBREV = re.compile(r"^-\s+([A-Za-z&]+):\s+(.+?)(?:\s+\(\d+\.\d+\))?\.\s*$", re.M)


@dataclass
class Section:
    number: str            # "4.2"
    title: str             # "Earned leave"
    body: str              # the text under the heading
    superseded: bool = False
    chapter: str = ""      # "Kinds of leave"
    tokens: list = field(default_factory=list)

    @property
    def label(self) -> str:
        return f"{self.number} {self.title}"


def parse_sections(text: str) -> list[Section]:
    """All ### sections, in order. The contents list and chapter intros are not sections.
    Superseded sections (Appendix A) are flagged so they can be kept out of the search."""
    matches = list(HEADING.finditer(text))
    chapters = [(m.start(), m.group(1)) for m in CHAPTER.finditer(text)]
    sections = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end]
        body = re.split(r"^##\s", body, maxsplit=1, flags=re.M)[0].strip()   # stop at the next chapter heading
        number, title = m.group(1), m.group(2)
        chapter = next((c for pos, c in reversed(chapters) if pos < m.start()), "")
        sections.append(Section(number, title, body, number.startswith("A.") or "superseded" in title.lower(), chapter))
    for s in sections:
        s.tokens = tokenize(s.chapter + " " + s.title + " " + s.body)
    return sections


def parse_abbreviations(text: str) -> dict[str, str]:
    """Appendix B lines like '- CL: casual leave (4.1).' -> {'cl': 'casual leave'}."""
    start = text.find("### B.1")
    if start < 0:
        return {}
    return {m.group(1).lower(): m.group(2).strip().lower() for m in ABBREV.finditer(text[start:])}


def fixed_windows(sections: list[Section], size: int = 80, step: int = 40) -> list[Section]:
    """Alternative chunking used only in the research comparison: fixed word windows with overlap.
    Each window remembers the section it started in."""
    out = []
    for s in sections:
        words = (s.title + " " + s.body).split()
        for i in range(0, max(1, len(words) - size + step), step):
            w = Section(s.number, s.title, " ".join(words[i:i + size]), s.superseded, s.chapter)
            w.tokens = tokenize(w.title + " " + w.body)
            out.append(w)
    return out
