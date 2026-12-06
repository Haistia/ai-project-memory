"""Path map: writes every file in the repository to PATHS.md with a one-line description.

The agent answers "where is X" from this file instead of Glob/Grep rounds. Crowded folders
(journal, outputs) are folded into one line, so the map does not grow with them.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import os
import re
from pathlib import Path

from .config import Config
from .textutil import est_tokens, split_frontmatter

TEXT_EXT = {".md", ".py", ".ps1", ".psm1", ".sh", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".php", ".json",
            ".yml", ".yaml", ".toml", ".ini", ".cfg", ".txt", ".html", ".css", ".sql", ".bat", ".cmd"}


def _excluded(rel: str, name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(name, p) for p in patterns)


def describe(path: Path) -> str:
    """One-line description of a file. Reads the first 40 lines at most."""
    if path.suffix.lower() not in TEXT_EXT:
        return ""
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            head = "".join([next(fh, "") for _ in range(40)])
    except OSError:
        return ""
    ext = path.suffix.lower()
    desc = ""
    if ext == ".md":
        fm, body, _ = split_frontmatter(head)
        desc = str(fm.get("description") or fm.get("name") or "")
        if not desc:
            for line in body.splitlines():
                s = line.strip()
                if s.startswith("#"):
                    desc = s.lstrip("# ").strip()
                    break
    elif ext == ".py":
        m = re.search(r'^\s*(?:"""|\'\'\')\s*(.+?)\s*$', head, re.M)
        desc = m.group(1).strip('"\' ') if m else ""
        if not desc:
            m = re.search(r"^#(?!!)\s*(.+)$", head, re.M)
            desc = m.group(1) if m else ""
    elif ext in (".ps1", ".psm1"):
        m = re.search(r"\.SYNOPSIS\s*\n\s*(.+)", head)
        if not m:
            m = re.search(r"^#(?!requires)\s*(.+)$", head, re.M | re.I)
        desc = m.group(1) if m else ""
    elif ext in (".js", ".mjs", ".ts", ".tsx", ".jsx", ".php", ".css", ".sh"):
        m = re.search(r"^\s*(?://|#(?!!)|\*|/\*\*?)\s*([A-Za-zÇĞİÖŞÜçğıöşü].+?)\s*(?:\*/)?$", head, re.M)
        desc = m.group(1) if m else ""
    desc = re.sub(r"\s+", " ", desc).strip()
    return desc[:110] + ("..." if len(desc) > 110 else "")


def build(cfg: Config) -> tuple[str, dict]:
    root = cfg.root
    patterns = list(cfg["map"]["exclude"]) + [cfg["map"]["output"]]
    fold_over = int(cfg["map"].get("fold_over", 25))
    groups: dict[str, list[Path]] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        rel_dir = "" if d == root else d.relative_to(root).as_posix()
        dirnames[:] = sorted(
            n for n in dirnames
            if not _excluded(f"{rel_dir}/{n}/x".lstrip("/"), f"{n}/x", patterns)
        )
        files = []
        for n in sorted(filenames):
            rel = f"{rel_dir}/{n}".lstrip("/")
            if not _excluded(rel, n, patterns):
                files.append(d / n)
        if files:
            groups[rel_dir] = files

    total = sum(len(v) for v in groups.values())
    today = dt.date.today().isoformat()
    lines = [
        "# PATHS.md: every path in the repository",
        "",
        f"<!-- GENERATED: brainkit map, {today}. Do not edit; regenerate with: python bin/brainkit.py map -->",
        "",
        f"{total} files, {len(groups)} folders. Look here before searching for a file; for content search use",
        "`python bin/brainkit.py search \"question\"` (results are `path:line`; read only that range).",
        "",
    ]
    for rel_dir in sorted(groups, key=lambda s: (s.count("/"), s)):
        files = groups[rel_dir]
        title = rel_dir + "/" if rel_dir else "root"
        if len(files) > fold_over:
            exts = sorted({f.suffix.lower() or "(no extension)" for f in files})
            newest = max(files, key=lambda f: f.stat().st_mtime).name
            lines.append(f"- `{title}` {len(files)} files ({', '.join(exts[:6])}); newest: `{newest}`")
            continue
        lines.append(f"\n## {title}\n")
        for f in files:
            rel = f.relative_to(root).as_posix()
            desc = describe(f)
            lines.append(f"- `{rel}`" + (f": {desc}" if desc else ""))
    text = "\n".join(lines).rstrip() + "\n"
    return text, {"files": total, "dirs": len(groups), "tokens": est_tokens(text)}


def write(cfg: Config) -> dict:
    text, info = build(cfg)
    out = cfg.root / cfg["map"]["output"]
    out.write_text(text, encoding="utf-8")
    info["output"] = cfg.rel(out)
    return info
