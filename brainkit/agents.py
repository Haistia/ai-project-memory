"""Registers department folders as Claude Code subagents.

Claude Code loads subagents from `.claude/agents/`, not from `agents/`. This module bridges the two:
  agents/<dept>/AGENT.md  ->  .claude/agents/dept-<dept>.md  (a thin router; the identity stays in the repo)
  agents/<role>.md        ->  .claude/agents/<role>.md        (only if its frontmatter has a name)

Generated files are not edited by hand: change the source and run the command again. A file that
does not carry the generated marker (written by hand) is never overwritten. Generated agents get no
`model:` line, so they run on the session model and model choice stays in the user's settings.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import Config
from .textutil import split_frontmatter

MARK = "<!-- GENERATED: brainkit agents sync"
SKIP = {"standard-agent", "orchestrator"}


def _description(agent_md: Path) -> str:
    fm, body, _ = split_frontmatter(agent_md.read_text(encoding="utf-8", errors="replace"))
    if fm.get("description"):
        return str(fm["description"])
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^#{2,3}\s*(Mission|Purpose|Misyon|Görev|Amaç)", line, re.I):
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith("#"):
                    return nxt.strip()
    for line in lines:
        s = line.strip()
        if s and not s.startswith(("#", "|", "-", ">", "<!--")):
            return s
    return ""


def _clip(s: str, n: int = 170) -> str:
    s = re.sub(r"\s+", " ", s).strip().replace('"', "'")
    return s if len(s) <= n else s[: n - 3].rstrip() + "..."


def render_dept(cfg: Config, dept: str, src: Path) -> str:
    desc = _clip(f"{cfg['project']} {dept} department. {_description(src)}")
    extra = [f"`agents/{dept}/{f}`" for f in ("RULES.md", "MEMORY.md") if (src.parent / f).is_file()]
    reads = [f"`agents/{dept}/AGENT.md`", *extra, "`STANDARDS.md` (evidence and approval sections)"]
    steps = "\n".join(f"{i}. {r}" for i, r in enumerate(reads, 1))
    return (
        f"---\nname: dept-{dept}\ndescription: \"{desc}\"\n---\n"
        f"{MARK}, source: agents/{dept}/AGENT.md. Do not edit by hand. -->\n\n"
        f"You are the **{dept}** department of the {cfg['project']} project brain. This file only routes; "
        "your identity lives in the repository. All paths are relative to the project root.\n\n"
        f"Before you start, read in this order:\n\n{steps}\n\n"
        "Working rules:\n\n"
        f"- Look up files in `{cfg['map']['output']}` before searching; for content use "
        "`python bin/brainkit.py search \"question\"`. "
        "Results are `path:line` ranges; read that range, not the whole file.\n"
        f"- Write output only under `outputs/{dept}/`, with a `YYYY-MM-DD_` prefix.\n"
        "- Record the result under `journal/entries/` with frontmatter. The journal is the only channel "
        "between departments.\n"
        "- Say \"done\" only with evidence: the command you ran, the expected output, the actual output. "
        "Mark anything you could not verify as `TBD`.\n"
        "- Outbound work (push, PR, messages, publishing) needs approval: prepare the draft and stop.\n"
    )


def render_role(src: Path) -> str | None:
    text = src.read_text(encoding="utf-8", errors="replace")
    fm, body, _ = split_frontmatter(text)
    if not fm.get("name"):
        return None
    head, _, _ = text.partition("\n---\n") if text.startswith("---") else ("", "", "")
    head_lines = [line for line in head.splitlines() if not line.startswith("model:")]  # session model applies
    return "\n".join(head_lines) + f"\n---\n{MARK}, source: {src.name}. Do not edit by hand. -->\n" + body.lstrip("\n")


def plan(cfg: Config) -> dict[Path, str]:
    agents_dir = cfg.root / "agents"
    out_dir = cfg.root / ".claude" / "agents"
    want: dict[Path, str] = {}
    if not agents_dir.is_dir():
        return want
    for d in sorted(p for p in agents_dir.iterdir() if p.is_dir()):
        if d.name in SKIP or d.name.startswith(("_", ".")):
            continue
        src = d / "AGENT.md"
        if src.is_file():
            want[out_dir / f"dept-{d.name}.md"] = render_dept(cfg, d.name, src)
    for f in sorted(agents_dir.glob("*.md")):
        content = render_role(f)
        if content:
            want[out_dir / f.name] = content
    return want


def sync(cfg: Config, check: bool = False) -> dict:
    want = plan(cfg)
    out_dir = cfg.root / ".claude" / "agents"
    written, same, skipped, stale = [], [], [], []
    for path, content in want.items():
        if path.is_file():
            cur = path.read_text(encoding="utf-8", errors="replace")
            if MARK not in cur:
                skipped.append(path.name)  # written by hand: leave it alone
                continue
            if cur == content:
                same.append(path.name)
                continue
        written.append(path.name)
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if out_dir.is_dir():
        for p in out_dir.glob("*.md"):
            if p not in want and MARK in p.read_text(encoding="utf-8", errors="replace"):
                stale.append(p.name)
                if not check:
                    p.unlink()
    return {"written": written, "same": same, "skipped_manual": skipped, "removed": stale,
            "drift": bool(written or stale)}
