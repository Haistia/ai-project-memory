"""Setup (init) and health check (doctor).

init never overwrites an existing file: template files are copied only when missing, the hook
settings are merged (only brainkit's own entries are replaced), and an existing vault only gets
missing system files and a new project folder. init writes no env, model or availableModels keys
into project settings: project settings take precedence over user settings and would override them.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from . import agents, pathmap, rag, vault
from .config import CONFIG_NAME, Config

PKG = Path(__file__).resolve().parent
TEMPLATES = PKG / "templates"
HOOK_EVENTS = {
    "SessionStart": ("start", None, 30),
    "UserPromptSubmit": ("route", None, 15),
    "PostToolUse": ("post", "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell|mcp__brainkit__log", 15),
    "Stop": ("stop", None, 20),
}


def _python() -> str:
    return Path(sys.executable).as_posix()


def _hook_cmd(mode: str) -> str:
    return f"\"{_python()}\" \"$CLAUDE_PROJECT_DIR/bin/brainkit.py\" hook {mode}"


def write_hooks(root: Path) -> Path:
    path = root / ".claude" / "settings.local.json"
    data = {}
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8") or "{}")
        shutil.copy2(path, path.with_suffix(".json.bak-brainkit"))
    hooks = data.setdefault("hooks", {})
    for event, (mode, matcher, timeout) in HOOK_EVENTS.items():
        entries = [e for e in hooks.get(event, [])
                   if not any("brainkit.py\" hook" in h.get("command", "") for h in e.get("hooks", []))]
        entry = {"hooks": [{"type": "command", "command": _hook_cmd(mode), "timeout": timeout}]}
        if matcher:
            entry = {"matcher": matcher, **entry}
        entries.append(entry)
        hooks[event] = entries
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_mcp(root: Path) -> Path:
    path = root / ".mcp.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data.setdefault("mcpServers", {})["brainkit"] = {
        "command": _python(),
        "args": [(root / "bin" / "brainkit.py").as_posix(), "mcp"],
        "env": {"BRAINKIT_ROOT": root.as_posix()},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def copy_project_templates(root: Path, project: str) -> list[str]:
    created = []
    src_root = TEMPLATES / "project"
    for src in src_root.rglob("*"):
        rel = src.relative_to(src_root)
        dest = root / rel
        if src.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        elif not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(src.read_text(encoding="utf-8").replace("{{PROJECT}}", project), encoding="utf-8")
            created.append(rel.as_posix())
    return created


LAUNCHER = '''#!/usr/bin/env python3
"""brainkit entry point. Hooks and the MCP server call this file; no package install is needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brainkit.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
'''


def ensure_launcher(root: Path) -> Path | None:
    """Hooks call `bin/brainkit.py`. If only the package folder was copied into a project, or init runs
    from a separate checkout, the launcher is missing; write it here and point it at the package."""
    path = root / "bin" / "brainkit.py"
    if path.is_file():
        return None
    text = LAUNCHER
    try:
        rel = PKG.parent.resolve().relative_to(root.resolve())
        if rel.as_posix() != ".":
            text = text.replace("resolve().parent.parent))", f"resolve().parent.parent / {rel.as_posix()!r}))")
    except ValueError:
        text = text.replace("str(Path(__file__).resolve().parent.parent)", repr(PKG.parent.resolve().as_posix()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def ensure_gitignore(root: Path) -> None:
    gi = root / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.is_file() else []
    for want in (".brainkit/", ".claude/settings.local.json", ".claude/*.bak-brainkit", ".mcp.json"):
        if want not in lines:
            lines.append(want)
    gi.write_text("\n".join(lines) + "\n", encoding="utf-8")


def init(root: Path, project: str, vault_path: str | None, hooks: bool = True, mcp: bool = True) -> list[str]:
    report = []
    cfg_path = root / CONFIG_NAME
    if not cfg_path.is_file():
        cfg_path.write_text(json.dumps({"project": project}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report.append(f"created: {CONFIG_NAME}")
    created = copy_project_templates(root, project)
    if ensure_launcher(root):
        created.append("bin/brainkit.py")
    if created:
        report.append(f"copied from templates ({len(created)}): " + ", ".join(created[:12])
                      + (" ..." if len(created) > 12 else ""))
    cfg = Config(root)
    cfg.data["project"] = project
    if vault_path:
        vp = Path(vault_path).expanduser()
        proj_dir, vcreated = vault.install_template(TEMPLATES / "vault", vp, project)
        cfg.data["vault"] = vault_path
        cfg.data["vault_project_dir"] = proj_dir.name
        report.append(f"vault: {vp} (project folder {proj_dir.name}, {len(vcreated)} new files)")
    cfg.save()
    if hooks:
        report.append(f"hooks: {cfg.rel(write_hooks(root))}")
    if mcp:
        report.append(f"MCP server: {cfg.rel(write_mcp(root))}")
    ensure_gitignore(root)
    cfg = Config(root)
    a = agents.sync(cfg)
    report.append(f"subagents: {len(a['written'])} written, {len(a['same'])} unchanged")
    m = pathmap.write(cfg)
    report.append(f"path map: {m['output']} ({m['files']} files, ~{m['tokens']} tokens)")
    r = rag.index(cfg)
    report.append(f"RAG: {r['files']} files, {r['chunks']} chunks, embeddings {r['embeddings']}")
    if cfg.vault:
        s = vault.sync(cfg)
        report.append(f"vault sync: {s['notes']} notes, {len(s['errors'])} errors, {len(s['warnings'])} warnings")
    return report


def doctor(cfg: Config) -> tuple[list[str], int]:
    lines, bad = [], 0

    def item(ok: bool, text: str, info: bool = False):
        nonlocal bad
        tag = "OK  " if ok else ("INFO" if info else "FAIL")
        if not ok and not info:
            bad += 1
        lines.append(f"[{tag}] {text}")

    item(sys.version_info >= (3, 10), f"Python {sys.version.split()[0]} (3.10 or later required)")
    item(cfg.path.is_file(), f"{CONFIG_NAME} ({cfg.root})")
    vraw = cfg.get("vault") or ""
    item(bool(cfg.vault), f"vault: {vraw or 'not set'}", info=not vraw)
    if cfg.vault:
        item(bool(cfg.vault_project and cfg.vault_project.is_dir()), f"project folder: {cfg.get('vault_project_dir')}")
    item((cfg.root / cfg["map"]["output"]).is_file(), f"path map {cfg['map']['output']}")
    if rag.db_path(cfg).exists():
        st = rag.stats(cfg)
        item(st["chunks"] > 0, f"RAG index: {st['files']} files, {st['chunks']} chunks, {st['vectors']} vectors")
    else:
        item(False, "no RAG index: python bin/brainkit.py index")
    try:
        import fastembed  # noqa: F401
        item(True, "fastembed installed (hybrid search available: set rag.embeddings to auto)", info=True)
    except ImportError:
        item(False, "fastembed not installed: BM25 only (pip install fastembed for semantic search)", info=True)
    hook_files = [cfg.root / ".claude" / n for n in ("settings.local.json", "settings.json")]
    hooked = any(p.is_file() and "brainkit.py" in p.read_text(encoding="utf-8") for p in hook_files)
    item(hooked, "Claude Code hooks (.claude/settings.local.json)")
    mcp = cfg.root / ".mcp.json"
    item(mcp.is_file() and "brainkit" in mcp.read_text(encoding="utf-8"), "MCP server (.mcp.json)")
    item((cfg.root / cfg["routing_table"]).is_file(), f"routing table {cfg['routing_table']}", info=True)
    gen = list((cfg.root / ".claude" / "agents").glob("dept-*.md")) if (cfg.root / ".claude" / "agents").is_dir() else []
    item(bool(gen), f"generated department subagents: {len(gen)}", info=True)
    return lines, bad
