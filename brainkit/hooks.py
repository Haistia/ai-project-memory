"""Claude Code hooks. Single entry point: `python bin/brainkit.py hook <start|route|post|stop>`.

start  SessionStart. Adds the board's section counts, the urgent items, the latest work-log entries
       and a tool hint to the context. Also runs after /clear and compaction. The output is short on
       purpose: counts and urgent items, not the whole board.
route  UserPromptSubmit. A department hint from the routing table and the 3 most relevant paths
       from RAG (paths, not content). Prints nothing when nothing matches: 0 tokens.
post   PostToolUse. A file write inside the project, or a shell command that counts as work, marks
       the session as "did work"; a write to the vault work log marks it as "log written".
stop   Stop. If work was done but no work-log entry was written, closing is blocked and the entry
       to write is shown. At most max_blocks times per session; after that only a warning.

The rule is enforced by a tool, not by text, because the agent that reads the rule is the same
agent that breaks it. A broken hook never breaks the session: every error exits with status 0.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

from . import rag, routing, vault
from .config import Config, _native

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
LOG_CMD = re.compile(r"brainkit(\.py)?[\"']?\s+log\b|-m\s+brainkit\s+log\b")


def load_payload() -> dict:
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    except Exception:
        return {}
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:  # unescaped Windows backslashes: double them once and retry
            return json.loads(re.sub(r'\\(?![\\/"bfnrtu])', r"\\\\", raw))
        except Exception:
            return {}


def _utf8_stdout() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def emit(obj) -> None:
    _utf8_stdout()
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))


def _norm(p) -> str:
    s = str(p).replace("\\", "/").rstrip("/").lower()
    # A Git Bash / MSYS path (/c/Users/...) must compare equal to the Windows path (c:/users/...).
    m = re.match(r"^/([a-z])/(.*)$", s)
    return f"{m.group(1)}:/{m.group(2)}" if m else s


def _real(p) -> str:
    """_norm of the resolved path. Config.root is resolved, so a path the tool reports through a link
    or a Windows 8.3 short name (C:/Users/RUNNER~1/...) must be resolved too before the prefix check."""
    try:
        return _norm(os.path.realpath(_native(str(p))))
    except (OSError, ValueError):
        return _norm(p)


class Guard:
    def __init__(self, cfg: Config, sid: str):
        self.cfg = cfg
        self.sid = re.sub(r"[^A-Za-z0-9_-]", "_", sid or "global")
        self.dir = cfg.state_dir / "guard"
        self.dir.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - 7 * 86400
        for f in self.dir.glob("*"):
            try:
                if f.is_file() and f.stat().st_mtime < cutoff:
                    f.unlink()
            except OSError:
                pass

    def marker(self, kind: str) -> Path:
        return self.dir / f"{self.sid}.{kind}"

    def mark(self, kind: str, note: str) -> None:
        self.marker(kind).write_text(note[:200], encoding="utf-8")

    def has(self, kind: str) -> bool:
        return self.marker(kind).exists()


# --------------------------------------------------------------------------- start

def board_summary(board: Path) -> tuple[list[str], list[str]]:
    if not board.is_file():
        return [], []
    counts, urgent, section, n = [], [], None, 0
    for line in board.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            if section is not None:
                counts.append(f"{section} {n}")
            section, n = line[3:].strip(), 0
        elif line.lstrip().startswith("- [ ]") and section is not None:
            n += 1
            if section.lower().startswith(("urgent", "acil")) and len(urgent) < 5:
                urgent.append(re.sub(r"\s+", " ", line.strip()[6:])[:150])
    if section is not None:
        counts.append(f"{section} {n}")
    counts = [c for c in counts if not c.lower().startswith(("recently closed", "son kapanan"))]
    return counts, urgent


def latest_log(cfg: Config, limit: int = 5) -> list[str]:
    out = []
    today = dt.date.today()
    prev = today.replace(day=1) - dt.timedelta(days=1)
    for day in (today, prev):
        p = vault.log_path(cfg, day)
        if p and p.is_file():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("### "):
                    out.append(line[4:].strip())
                    if len(out) >= limit:
                        return out
    return out


def do_start(cfg: Config, payload: dict) -> None:
    lines = [f"[brainkit] {cfg['project']} project brain."]
    pm = cfg.root / cfg["map"]["output"]
    if pm.is_file():
        age = (time.time() - pm.stat().st_mtime) / 86400
        lines.append(f"- Read {cfg['map']['output']} before searching for files (generated {age:.0f} days ago). "
                     "Content search: MCP brainkit search or `python bin/brainkit.py search \"question\"`; "
                     "results are path:line, read only that range.")
    if cfg["rag"].get("auto_index_on_start") and rag.db_path(cfg).exists():
        try:
            if rag.embed_model_name(cfg) is None:
                res = rag.index(cfg, use_embeddings=False)
                if res["indexed"] or res["pruned"]:
                    lines.append(f"- RAG index updated: {res['indexed']} files indexed, {res['pruned']} removed.")
            else:
                lines.append("- Embeddings are on: the hook does not re-index; run `brainkit index` when needed.")
        except Exception as exc:  # an index error does not break the session
            lines.append(f"- RAG index could not be updated: {exc}")
    proj = cfg.vault_project
    if proj and proj.is_dir():
        counts, urgent = board_summary(proj / "OPEN_ITEMS.md")
        if counts:
            lines.append(f"- Open items board ({proj.name}/OPEN_ITEMS.md): " + "; ".join(counts))
        if urgent:
            lines.append("- Urgent: " + " | ".join(urgent))
        entries = latest_log(cfg)
        lines.append(f"- Latest work-log entries ({proj.name}/LOG):" + ("" if entries else " none"))
        lines += [f"  {e}" for e in entries]
        lines.append("- Rule: a session that did work adds a work-log entry with `python bin/brainkit.py log` "
                     "before it closes; the stop hook enforces this. For 'what is left', check the board first, "
                     "then the real state (repo, live system).")
    emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "\n".join(lines)}})


# --------------------------------------------------------------------------- route

def do_route(cfg: Config, payload: dict) -> None:
    prompt = str(payload.get("prompt", ""))
    if not prompt.strip() or prompt.lstrip().startswith("/"):
        return
    out = []
    table = cfg.root / cfg["routing_table"]
    hint = routing.suggest(prompt, table, cfg.root, Path.home())
    if hint:
        out.append(hint)
    if cfg["rag"].get("prompt_hint") and rag.db_path(cfg).exists():
        hits = rag.search(cfg, prompt[:500], top_k=3, mode="bm25",
                          min_terms=int(cfg["rag"].get("prompt_hint_min_terms", 2)))
        if hits:
            paths = [f"{h['path']}:{h['start']}-{h['end']}" for h in hits]
            out.append("[related paths] " + "; ".join(dict.fromkeys(paths))
                       + " (try these first; do not read whole files)")
    if out:
        _utf8_stdout()
        print("\n".join(out))


# --------------------------------------------------------------------------- post

def do_post(cfg: Config, payload: dict) -> None:
    g = Guard(cfg, str(payload.get("session_id", "")))
    tool = payload.get("tool_name", "")
    ti = payload.get("tool_input") or {}
    tr = payload.get("tool_response") or {}
    vroot = cfg.vault
    logdir = (cfg.vault_project / "LOG") if cfg.vault_project else None
    if tool.startswith("mcp__brainkit__log") or tool.endswith("__brainkit__log"):
        g.mark("log", "mcp: brainkit log")
        return
    if tool in WRITE_TOOLS:
        path = (tr.get("filePath") if isinstance(tr, dict) else None) or ti.get("file_path") or ti.get("notebook_path")
        if not path:
            return
        n = _real(path)
        if vroot and n.startswith(_real(vroot)):
            g.mark("vault", str(path))
            if logdir and n.startswith(_real(logdir)):
                g.mark("log", str(path))
        elif n.startswith(_real(cfg.root)) and "/.brainkit/" not in n:
            g.mark("work", str(path))
    elif tool in SHELL_TOOLS:
        cmd = str(ti.get("command") or "")
        if LOG_CMD.search(cmd):
            g.mark("log", "command: brainkit log")
            return
        for pat in cfg["guard"].get("work_commands", []):
            if re.search(pat, cmd, re.I):
                g.mark("work", "command: " + " ".join(cmd.split())[:150])
                return


# --------------------------------------------------------------------------- stop

def do_stop(cfg: Config, payload: dict) -> None:
    if not cfg["guard"].get("enabled", True) or not cfg.vault_project:
        return
    sid = str(payload.get("session_id", ""))
    g = Guard(cfg, sid)
    if not g.has("work") or g.has("log"):
        return
    max_blocks = int(cfg["guard"].get("max_blocks", 3))
    bf = g.marker("blocks")
    try:
        n = int(bf.read_text(encoding="utf-8").strip() or 0)
    except Exception:
        n = 0
    if n >= max_blocks:
        emit({"systemMessage": "Closing without a vault work-log entry: this session's work is not recorded."})
        return
    bf.write_text(str(n + 1), encoding="utf-8")
    last = g.marker("work").read_text(encoding="utf-8", errors="replace").strip()
    lp = vault.log_path(cfg)
    reason = (
        f"Work was done in this session (last trace: {last}) but no entry was added to the vault work log.\n\n"
        "Before closing, run this (fill in the values):\n"
        f"python bin/brainkit.py log --session {re.sub(r'[^A-Za-z0-9_-]', '', sid)[:8]} "
        "--topic \"<topic>\" --done \"<what changed, one or two sentences>\" "
        "--out \"<none | push/PR/message, and who approved it>\" "
        "--evidence \"<file paths, command output, PR>\" --open \"<added / closed / unchanged>\"\n\n"
        f"Target file: {lp}. If an open item was added or closed, update the OPEN_ITEMS.md board too. "
        f"This reminder appears at most {max_blocks} times per session."
    )
    emit({"decision": "block", "reason": reason})


def main(mode: str) -> int:
    try:
        payload = load_payload()
        cfg = Config()
        {"start": do_start, "route": do_route, "post": do_post, "stop": do_stop}[mode](cfg, payload)
    except Exception as exc:  # a broken hook does not break the session
        if mode in ("start", "stop"):
            try:
                emit({"systemMessage": f"brainkit {mode} hook failed: {exc}"})
            except Exception:
                pass
    return 0
