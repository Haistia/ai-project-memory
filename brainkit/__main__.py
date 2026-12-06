"""brainkit command line. Usage: python bin/brainkit.py <command> (or python -m brainkit)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def _out(text: str) -> None:
    print(text)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="brainkit",
        description="Project brain for Claude Code: vault memory, line-addressed search, session hooks",
    )
    ap.add_argument("--version", action="version", version=f"brainkit {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="set up the project: templates, vault, hooks, MCP server, path map, index")
    p.add_argument("--project", required=True, help="project name, e.g. myapp")
    p.add_argument("--vault", help="path of the Obsidian vault, e.g. ~/vault (created if missing)")
    p.add_argument("--no-hooks", action="store_true", help="do not write Claude Code hooks")
    p.add_argument("--no-mcp", action="store_true", help="do not write .mcp.json")

    sub.add_parser("doctor", help="check the installation")
    sub.add_parser("map", help="write the PATHS.md path map")

    p = sub.add_parser("index", help="update the RAG index (changed files only)")
    p.add_argument("--force", action="store_true", help="re-index every file")
    p.add_argument("--stats", action="store_true", help="print index statistics")

    p = sub.add_parser("search", help="RAG search; results are path:line ranges")
    p.add_argument("query")
    p.add_argument("--top-k", type=int)
    p.add_argument("--source", help="source label: knowledge, journal, outputs, vault, root, ...")
    p.add_argument("--mode", choices=["auto", "bm25", "vector"], default="auto")
    p.add_argument("--full", action="store_true", help="print the whole chunk text")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("vault", help="Obsidian vault commands")
    vs = p.add_subparsers(dest="vcmd", required=True)
    q = vs.add_parser("sync", help="rebuild the registry, alias and index blocks; check links")
    q.add_argument("--check", action="store_true", help="check only, write nothing")
    q.add_argument("--style", action="store_true", help="also warn about em and en dashes")
    q = vs.add_parser("new", help="create an entity note")
    q.add_argument("type", help="client, project, decision, dev, infra, communication, sop, research, kb")
    q.add_argument("name")
    q.add_argument("--alias", action="append", default=[])
    q = vs.add_parser("resolve", help="find the note for a name or alias")
    q.add_argument("name")

    p = sub.add_parser("log", help="add an entry to the monthly work log in the vault")
    p.add_argument("--topic", required=True)
    p.add_argument("--done", required=True)
    p.add_argument("--out", default="none", help="outbound work: none | push/PR/message, and who approved it")
    p.add_argument("--evidence", default="")
    p.add_argument("--open", dest="open_items", default="unchanged")
    p.add_argument("--session", default="")

    p = sub.add_parser("agents", help="generate .claude/agents subagents from the department folders")
    p.add_argument("action", choices=["sync"])
    p.add_argument("--check", action="store_true", help="write nothing; exit 1 if generated files are out of date")

    sub.add_parser("check", help="check the structure contract")
    p = sub.add_parser("secrets", help="scan for exposed secrets (values are never printed)")
    p.add_argument("paths", nargs="*")
    p = sub.add_parser("deliver", help="delivery gate")
    p.add_argument("path")
    p.add_argument("--forbidden", default="", help="comma-separated names that must not appear, e.g. other clients")

    p = sub.add_parser("cost", help="per-session token load and RAG savings")
    p.add_argument("--query")

    p = sub.add_parser("brain", help="copy the generic files listed in BRAIN_MANIFEST.md to a sibling repo")
    p.add_argument("action", choices=["status", "push"])
    p.add_argument("target")
    p.add_argument("--apply", action="store_true")

    sub.add_parser("mcp", help="stdio MCP server (started by Claude Code)")
    p = sub.add_parser("hook", help="Claude Code hook (called from settings)")
    p.add_argument("mode", choices=["start", "route", "post", "stop"])
    return ap


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)

    if args.cmd == "hook":
        from . import hooks
        return hooks.main(args.mode)
    if args.cmd == "mcp":
        from . import mcp_server
        return mcp_server.serve()
    if args.cmd == "init":
        from . import setup
        for line in setup.init(Path.cwd(), args.project, args.vault, not args.no_hooks, not args.no_mcp):
            _out("- " + line)
        _out("\nNext: open Claude Code in this folder and approve the project MCP server on first start.")
        return 0

    from .config import Config
    cfg = Config()

    if args.cmd == "doctor":
        from . import setup
        lines, bad = setup.doctor(cfg)
        _out("\n".join(lines))
        return 1 if bad else 0
    if args.cmd == "map":
        from . import pathmap
        info = pathmap.write(cfg)
        _out(f"{info['output']}: {info['files']} files, {info['dirs']} folders, ~{info['tokens']} tokens")
        return 0
    if args.cmd == "index":
        from . import rag
        if args.stats:
            _out(json.dumps(rag.stats(cfg), ensure_ascii=False, indent=2))
            return 0
        r = rag.index(cfg, force=args.force)
        _out(" ".join(f"{k}={v}" for k, v in r.items()))
        return 0
    if args.cmd == "search":
        from . import rag
        hits = rag.search(cfg, args.query, top_k=args.top_k, source=args.source, mode=args.mode)
        _out(json.dumps(hits, ensure_ascii=False, indent=2) if args.json else rag.format_hits(hits, with_text=args.full))
        return 0
    if args.cmd == "vault":
        from . import vault
        if args.vcmd == "sync":
            r = vault.sync(cfg, write=not args.check, style_dashes=args.style)
            _out(f"{r['notes']} notes ({r['with_id']} with an id). Changed: {', '.join(r['changed']) or 'none'}. "
                 f"Mirror: {r['mirrored']} written, {r['removed']} removed.")
            for e in r["errors"]:
                _out(f"ERROR {e}")
            for w in r["warnings"][:50]:
                _out(f"warn  {w}")
            if len(r["warnings"]) > 50:
                _out(f"warn  ... and {len(r['warnings']) - 50} more warnings")
            return 1 if r["errors"] else 0
        if args.vcmd == "new":
            p = vault.new_note(cfg, args.type, args.name, args.alias)
            _out(f"created: {p}\nNext: fill the sections with evidence, then run: python bin/brainkit.py vault sync")
            return 0
        if args.vcmd == "resolve":
            _out(json.dumps(vault.resolve(cfg, args.name), ensure_ascii=False, indent=2))
            return 0
    if args.cmd == "log":
        from . import vault
        p = vault.add_log(cfg, args.topic, args.done, args.out, args.evidence, args.open_items, args.session)
        _out(f"entry added: {p}")
        return 0
    if args.cmd == "agents":
        from . import agents
        r = agents.sync(cfg, check=args.check)
        _out(json.dumps(r, ensure_ascii=False, indent=2))
        return 1 if (args.check and r["drift"]) else 0
    if args.cmd == "check":
        from . import gates
        v = gates.check(cfg)
        for code, path, msg in v:
            _out(f"{code}  {path}: {msg}")
        _out(f"violations: {len(v)}" if v else "clean")
        return 1 if v else 0
    if args.cmd == "secrets":
        from . import gates
        new, known = gates.secrets(cfg, [Path(p).resolve() for p in args.paths] or None)
        for row in new:
            _out(f"NEW    {row}")
        for row in known:
            _out(f"known  {row}")
        _out(f"{len(new)} new, {len(known)} known findings. Values were not printed.")
        return 1 if new else 0
    if args.cmd == "deliver":
        from . import gates
        forbidden = [x.strip() for x in args.forbidden.split(",") if x.strip()]
        rows = gates.deliver(cfg, Path(args.path).resolve(), forbidden)
        for r in rows:
            _out(r)
        _out("BLOCKED" if rows else "PASSED")
        return 1 if rows else 0
    if args.cmd == "cost":
        from . import cost
        _out(cost.report(cfg, args.query))
        return 0
    if args.cmd == "brain":
        from . import brain
        target = Path(args.target).resolve()
        if args.action == "status":
            rows = brain.status(cfg, target)
            for rel, st in rows:
                _out(f"{st:<36} {rel}")
            return 1 if any(st in ("MISSING", "DRIFTED") for _, st in rows) else 0
        for line in brain.push(cfg, target, apply=args.apply):
            _out(line)
        if not args.apply:
            _out("(dry run; add --apply to write)")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
