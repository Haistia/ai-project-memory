"""Minimal MCP server (stdio, JSON-RPC 2.0, one message per line). No dependencies.

Tools:
  search         RAG search; returns path:line, heading and chunk text
  paths          search in PATHS.md by path or description (instead of a Glob/Grep round)
  vault_resolve  finds the vault note for a name or alias
  log            adds an entry to the vault work log (the stop hook recognizes it)

The agent calls these tools before reading whole files; the results are short and carry their source.
"""
from __future__ import annotations

import json
import sys

from . import __version__, rag, vault
from .config import Config
from .textutil import fold

TOOLS = [
    {
        "name": "search",
        "description": "Keyword search (semantic too, if embeddings are enabled) over the project and the "
                       "Obsidian vault. Returns path:line ranges with the matching text; use it before "
                       "reading whole files.",
        "inputSchema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Question or keywords (English or Turkish)"},
            "top_k": {"type": "integer", "description": "Number of results (default 5)"},
            "source": {"type": "string", "description": "Source filter: knowledge, journal, outputs, vault, root, ..."},
        }, "required": ["query"]},
    },
    {
        "name": "paths",
        "description": "Search the PATHS.md path map for words in file paths or descriptions. "
                       "Use it before Glob/Grep.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "vault_resolve",
        "description": "Resolves a name used in conversation (client, project, decision) to its canonical "
                       "note in the Obsidian vault.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "log",
        "description": "Adds an entry to the monthly work log in the vault. Call it before a session that "
                       "did work ends.",
        "inputSchema": {"type": "object", "properties": {
            "topic": {"type": "string"}, "done": {"type": "string"}, "out": {"type": "string"},
            "evidence": {"type": "string"}, "open_items": {"type": "string"}, "session": {"type": "string"},
        }, "required": ["topic", "done"]},
    },
]


def _search(cfg: Config, args: dict) -> str:
    hits = rag.search(cfg, args["query"], top_k=int(args.get("top_k") or cfg["rag"].get("top_k", 5)),
                      source=args.get("source") or None)
    if not hits:
        return "No results. If the index is empty: python bin/brainkit.py index"
    parts = []
    for i, h in enumerate(hits, 1):
        head = f" > {h['heading']}" if h["heading"] else ""
        body = h["text"] if len(h["text"]) <= 1400 else h["text"][:1400] + " ..."
        parts.append(f"[{i}] {h['abs']}:{h['start']}-{h['end']}{head} (score {h['score']})\n{body}")
    return "\n\n".join(parts)


def _paths(cfg: Config, args: dict) -> str:
    pm = cfg.root / cfg["map"]["output"]
    if not pm.is_file():
        return "PATHS.md not found: python bin/brainkit.py map"
    terms = [t for t in fold(args["query"]).split() if t]
    rows = [line for line in pm.read_text(encoding="utf-8").splitlines()
            if line.startswith("- ") and all(t in fold(line) for t in terms)]
    return "\n".join(rows[:40]) or "No match."


def _resolve(cfg: Config, args: dict) -> str:
    return json.dumps(vault.resolve(cfg, args["name"]), ensure_ascii=False, indent=1) or "[]"


def _log(cfg: Config, args: dict) -> str:
    p = vault.add_log(cfg, args["topic"], args["done"], args.get("out") or "none", args.get("evidence") or "",
                      args.get("open_items") or "unchanged", args.get("session") or "")
    return f"Entry added: {p}"


HANDLERS = {"search": _search, "paths": _paths, "vault_resolve": _resolve, "log": _log}


def handle(cfg: Config, msg: dict) -> dict | None:
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notification: no reply
        return None
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion") or "2025-06-18"
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "brainkit", "version": __version__},
        }}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        name, args = params.get("name"), params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if fn is None:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool: {name}"}}
        try:
            text, is_error = fn(cfg, args), False
        except (Exception, SystemExit) as exc:
            text, is_error = f"error: {exc}", True
        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": is_error}}
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unsupported method: {method}"}}


def serve() -> int:
    cfg = Config()
    stdin = sys.stdin.buffer
    out = sys.stdout.buffer
    for raw in stdin:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            resp = handle(cfg, msg)
        if resp is not None:
            out.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
            out.flush()
    return 0
