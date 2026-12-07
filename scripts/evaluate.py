"""Measures the assistant on many handbooks made with different numbers.  Run:  python scripts/evaluate.py
Prints the tables used in RESEARCH.md. Use  --show-errors  to list the failures."""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from cases import build_blind, build_cases, build_heldout, make_handbook  # noqa: E402

EMAILS = ["student1@example.com", "student2@example.com", "student3@example.com", "student4@example.com", "student5@example.com"]


def simple(text: str) -> str:
    return " ".join(re.sub(r"(?<=\d),(?=\d)", "", str(text).lower().replace("₹", " ")).split())


def grade(case: dict, got: dict) -> dict:
    """Same checks as tests/test_sample.py."""
    asked_hr = got["section"] is None and "ask hr" in simple(got["answer"])
    if case["section"] is None:
        return {"refused_ok": asked_hr}
    num = re.search(r"\b([A-Z]\.\d+|\d+\.\d+)\b", str(got["section"] or ""))
    return {"section_ok": bool(num and num.group(1) == case["section"]),
            "fact_ok": all(re.search(rf"\b{re.escape(f)}\b", simple(got["answer"])) for f in case["facts"]),
            "wrong_refusal": asked_hr, "short_ok": len(got["answer"]) < 800}


def run(emails: list[str], salts: list[str], show_errors: bool, heldout: bool = False, blind: bool = False) -> dict:
    from assistant import answer
    stats = defaultdict(lambda: defaultdict(int))
    errors = []
    for email in emails:
        for salt in salts:
            path, v = make_handbook(email, salt)
            os.environ["HANDBOOK_PATH"] = str(path)
            for case in (build_blind(v) if blind else build_heldout(v) if heldout else build_cases(v)):
                got = answer(case["question"])
                r = grade(case, got)
                kind = case["kind"]
                stats[kind]["n"] += 1
                for k, val in r.items():
                    stats[kind][k] += int(val)
                ok = r.get("refused_ok") or (r.get("section_ok") and r.get("fact_ok") and r.get("short_ok"))
                stats[kind]["all_ok"] += int(bool(ok))
                if not ok:
                    errors.append((email, salt, case, got))
    if show_errors:
        seen = set()
        for email, salt, case, got in errors:
            if case["question"] in seen:
                continue
            seen.add(case["question"])
            print(f"\n[{case['kind']}] {case['question']}\n   want section {case['section']} facts {case['facts']}\n   got  {got['section']!r}: {got['answer'][:230]}")
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--show-errors", action="store_true")
    ap.add_argument("--heldout", action="store_true", help="use the second question set (written after tuning)")
    ap.add_argument("--blind", action="store_true", help="the third question set, used once")
    ap.add_argument("--emails", type=int, default=3)
    ap.add_argument("--salts", default=",x1")
    a = ap.parse_args()
    stats = run(EMAILS[:a.emails], a.salts.split(","), a.show_errors, a.heldout, a.blind)
    total = defaultdict(int)
    print("\n| Kind | Questions | Right section | Right fact | Fully right | Wrongly refused |\n|---|---|---|---|---|---|")
    for kind in ("plain", "paraphrase", "two_part", "trap", "refuse"):
        s = stats[kind]
        if kind == "refuse":
            print(f"| {kind} (not covered) | {s['n']} | - | - | said 'ask HR': {s['refused_ok']} | - |")
        else:
            print(f"| {kind} | {s['n']} | {s['section_ok']} | {s['fact_ok']} | {s['all_ok']} | {s['wrong_refusal']} |")
        total["n"] += s["n"]; total["ok"] += s["all_ok"]
    print(f"\nOverall fully right: {total['ok']} / {total['n']} = {100 * total['ok'] / total['n']:.1f}%")
