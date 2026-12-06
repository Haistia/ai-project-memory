"""Shared brain across repositories: copies the generic files listed in BRAIN_MANIFEST.md to sibling repos.

Rules:
- A MANAGED file is generic. It is not edited in a sibling repo; changes are made at the source.
- A MANAGED file must not carry project-specific content (client names, department lists). If it
  does, that content leaks into an unrelated repository.
- Derivation direction: if a file matured in another repo and was generalized here, it is never
  pushed back to that repo, because that would overwrite the more complete version. The manifest's
  "Origin" table records this.
- The default is a dry run; nothing is written without --apply.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .config import Config
from .textutil import fold, sha256_text

MANIFEST = "BRAIN_MANIFEST.md"


def read_manifest(root: Path) -> tuple[list[str], dict[str, str]]:
    p = root / MANIFEST
    if not p.is_file():
        raise SystemExit(f"{MANIFEST} not found. Template: brainkit/templates/project/{MANIFEST}")
    managed, origin, section = [], {}, ""
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = fold(line)
            continue
        m = re.match(r"^- `([^`]+)`", line)
        if m and "managed" in section:
            managed.append(m.group(1))
        m = re.match(r"^\|\s*`([^`]+)`\s*\|\s*([^|]+?)\s*\|", line)
        if m and ("origin" in section or "kaynak" in section):
            origin[m.group(1)] = m.group(2).strip()
    return managed, origin


def status(cfg: Config, target: Path) -> list[tuple[str, str]]:
    managed, origin = read_manifest(cfg.root)
    out = []
    for rel in managed:
        src, dst = cfg.root / rel, target / rel
        if not src.is_file():
            out.append((rel, "MISSING_IN_SOURCE"))
        elif fold(origin.get(rel, "")) == fold(target.name):
            out.append((rel, "NO_PUSH_BACK (originated in target)"))
        elif not dst.is_file():
            out.append((rel, "MISSING"))
        elif sha256_text(src.read_text(encoding="utf-8", errors="replace")) != sha256_text(
                dst.read_text(encoding="utf-8", errors="replace")):
            out.append((rel, "DRIFTED"))
        else:
            out.append((rel, "SAME"))
    return out


def push(cfg: Config, target: Path, apply: bool = False) -> list[str]:
    done = []
    for rel, st in status(cfg, target):
        if st in ("MISSING", "DRIFTED"):
            done.append(f"{'copied' if apply else 'would copy'}: {rel} ({st})")
            if apply:
                (target / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cfg.root / rel, target / rel)
    return done
