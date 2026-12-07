"""Research comparison for RESEARCH.md:  python scripts/compare.py
Measures which section each method finds (top-1 / top-3) for every covered question in tests/cases.py,
on several handbooks. Chunking: whole sections vs fixed 80-word windows. Retrieval: BM25 vs 3-gram vs hybrid."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from assistant.chunking import fixed_windows, parse_abbreviations, parse_sections  # noqa: E402
from assistant.retrieval import Index  # noqa: E402
from assistant.textutil import strip_injection  # noqa: E402
from cases import build_cases, build_heldout, make_handbook  # noqa: E402

EMAILS = ["student1@example.com", "student2@example.com", "student3@example.com"]


def top_numbers(index: Index, scores: list[float], k: int) -> list[str]:
    seen: list[str] = []
    for i in index.rank(scores):
        n = index.sections[i].number
        if n not in seen:
            seen.append(n)
        if len(seen) == k:
            break
    return seen


def main() -> None:
    results: dict = {}
    for email in EMAILS:
        for salt in ("", "x1"):
            path, v = make_handbook(email, salt)
            text = path.read_text(encoding="utf-8")
            sections = parse_sections(text)
            ab = parse_abbreviations(text)
            title = text.splitlines()[0].lstrip("# ")
            indexes = {"by section": Index(sections, ab, title), "fixed 80 words, overlap 40": Index(fixed_windows(sections), ab, title)}
            for case in build_cases(v) + build_heldout(v):
                if case["section"] is None or case["kind"] == "two_part":
                    continue
                q, _ = strip_injection(case["question"])
                for chunking, index in indexes.items():
                    groups = index.prepare(q)
                    if not groups:
                        continue
                    methods = {"BM25": index.bm25(groups), "3-gram cosine": index.char_sim(q), "hybrid (75/25)": index.hybrid(q, groups)}
                    for method, scores in methods.items():
                        r = results.setdefault((chunking, method), [0, 0, 0])
                        r[0] += 1
                        top = top_numbers(index, scores, 3)
                        r[1] += top[:1] == [case["section"]]
                        r[2] += case["section"] in top
    print("| Chunking | Retrieval | Questions | Right section on top | Right section in top 3 |\n|---|---|---|---|---|")
    for (chunking, method), (n, t1, t3) in sorted(results.items()):
        print(f"| {chunking} | {method} | {n} | {t1} ({100 * t1 / n:.0f}%) | {t3} ({100 * t3 / n:.0f}%) |")


if __name__ == "__main__":
    main()
