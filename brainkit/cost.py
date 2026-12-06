"""Token cost report: the approximate token load of everything loaded at session start.

Measure before optimizing. The report answers three questions:
1. How much context does every session spend before any work (boot files, subagent list)?
2. Which file has grown too large (split it or leave it to RAG)?
3. For one question, how much does RAG save (top-k chunks instead of the whole corpus)?

The estimate is rough: 4 characters = 1 token. Real counts can be higher, especially for Turkish
text. It is good enough for comparison, not for billing.
"""
from __future__ import annotations

from pathlib import Path

from . import rag
from .config import Config
from .textutil import est_tokens, split_frontmatter

WARN_TOKENS = 3000


def _row(label: str, tokens: int, note: str = "") -> str:
    return f"  {tokens:>7,}  {label}" + (f"  ({note})" if note else "")


def report(cfg: Config, query: str | None = None) -> str:
    lines = ["Fixed load per session (approximate tokens):"]
    total = 0
    user_md = Path.home() / ".claude" / "CLAUDE.md"
    candidates = [(user_md, "~/.claude/CLAUDE.md (user file, loaded in every project)")]
    candidates += [(cfg.root / f, f) for f in cfg["boot_files"]]
    for path, label in candidates:
        if not path.is_file():
            continue
        t = est_tokens(path.read_text(encoding="utf-8", errors="replace"))
        total += t
        lines.append(_row(label, t, "long: split it or leave it to RAG" if t > WARN_TOKENS else ""))
    agents_dir = cfg.root / ".claude" / "agents"
    if agents_dir.is_dir():
        desc_tokens, n = 0, 0
        for p in agents_dir.glob("*.md"):
            fm, _, _ = split_frontmatter(p.read_text(encoding="utf-8", errors="replace"))
            desc_tokens += est_tokens(f"{fm.get('name', '')}: {fm.get('description', '')}") + 4
            n += 1
        total += desc_tokens
        lines.append(_row(f".claude/agents list ({n} subagents, name and description only)", desc_tokens))
    lines.append(_row("TOTAL", total))
    lines.append("")
    pm = cfg.root / cfg["map"]["output"]
    if pm.is_file():
        lines.append("Read on demand:")
        lines.append(_row(cfg["map"]["output"], est_tokens(pm.read_text(encoding="utf-8", errors="replace")),
                          "read once before searching, instead of Glob/Grep rounds"))
    st = rag.stats(cfg) if rag.db_path(cfg).exists() else None
    if st:
        corpus = (st["chars"] + 3) // 4
        lines.append(_row(f"RAG corpus ({st['files']} files, {st['chunks']} chunks)", corpus, "never read in full"))
        if query:
            hits = rag.search(cfg, query)
            got = sum(est_tokens(h["text"]) for h in hits)
            ratio = (1 - got / corpus) * 100 if corpus else 0
            lines += ["", f"Query: {query!r}",
                      _row(f"top-{len(hits)} chunks", got),
                      f"  {ratio:.1f}% of the corpus is not read to answer this query."]
    else:
        lines.append("No RAG index: python bin/brainkit.py index")
    return "\n".join(lines)
