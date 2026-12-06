"""Routing table: matches the prompt against orchestrator/ROUTING_TABLE.md and suggests a department.

This is keyword matching, not a decision. With no match it prints nothing, so it costs zero tokens.
It reads the project's own table, so the keywords can be in the project's language; folding and the
suffix allowance handle Turkish as well as English.
"""
from __future__ import annotations

import re
from pathlib import Path

from .textutil import fold

PRIORITY = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "KRITIK": 0, "YUKSEK": 1, "ORTA": 2, "DUSUK": 3}
MAX_PROMPT_CHARS = 2000
MAX_SUGGESTIONS = 2


def parse_table(text: str) -> list[dict]:
    """Rows of tables whose header starts with 'Keywords | Department' (or 'Anahtar Kelimeler | Departman')."""
    rows, header = [], None
    for line in text.splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not "".join(cells).strip("-: "):
            continue
        h0 = fold(cells[0])
        if len(cells) > 1 and (h0.startswith("anahtar kelime") or h0.startswith("keyword")) \
                and fold(cells[1]) in ("departman", "department"):
            header = [fold(c) for c in cells]
            continue
        if header is None or len(cells) < len(header):
            continue
        row = dict(zip(header, cells))
        dept = (row.get("departman") or row.get("department") or "").strip("` ")
        if not dept:
            continue
        prio = (row.get("oncelik") or row.get("priority") or "").upper()
        rows.append({
            "dept": dept,
            "priority": PRIORITY.get(fold(prio).upper(), len(PRIORITY)),
            "helper": (row.get("yardimci") or row.get("helper") or "").strip(),
            "keywords": [k.strip() for k in cells[0].split(",") if k.strip()],
        })
    return rows


def matches(folded_prompt: str, keywords: list[str]) -> list[str]:
    found = []
    for kw in keywords:
        key = fold(kw)
        # Two-letter codes (UI, QA) match whole words only; longer keywords may carry a suffix
        # ("tests", or Turkish "kodu").
        tail = "" if len(key) <= 2 else r"[a-z']{0,5}"
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}{tail}(?![a-z0-9])", folded_prompt):
            found.append(kw)
    return found


def rank(prompt: str, rows: list[dict]) -> list[tuple[dict, list[str]]]:
    folded = fold(prompt[:MAX_PROMPT_CHARS])
    best: dict[str, tuple] = {}
    for order, row in enumerate(rows):
        found = matches(folded, row["keywords"])
        if not found:
            continue
        score = (row["priority"], -len(found), order)
        if row["dept"] not in best or score < best[row["dept"]][0]:
            best[row["dept"]] = (score, row, found)
    ordered = sorted(best.values(), key=lambda item: item[0])
    return [(row, found) for _, row, found in ordered[:MAX_SUGGESTIONS]]


def subagent_for(dept: str, root: Path, home: Path) -> str:
    if dept == "orchestrator":
        return "main session"
    if (root / ".claude" / "agents" / f"dept-{dept}.md").is_file():
        return f"dept-{dept}"
    if (home / ".claude" / "agents" / f"{dept}.md").is_file():
        return dept
    return "main session"


def suggest(prompt: str, table: Path, root: Path, home: Path) -> str:
    if not prompt.strip() or prompt.lstrip().startswith("/") or not table.is_file():
        return ""
    ranked = rank(prompt, parse_table(table.read_text(encoding="utf-8")))
    if not ranked:
        return ""
    parts = [f"{row['dept']} ({', '.join(found[:3])}) -> {subagent_for(row['dept'], root, home)}" for row, found in ranked]
    return "[routing hint] " + "; ".join(parts) + ". The main session decides."
