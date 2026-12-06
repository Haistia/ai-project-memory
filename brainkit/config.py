"""Configuration: reads brainkit.json and fills missing fields with defaults.

Root lookup order: the BRAINKIT_ROOT environment variable, then the first brainkit.json found
walking up from the working directory, then CLAUDE_PROJECT_DIR, then the package's parent folder.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path

CONFIG_NAME = "brainkit.json"
STATE_DIR = ".brainkit"

DEFAULTS: dict = {
    "project": "project",
    # Path of the Obsidian vault; "~" is allowed. Empty means the vault features are off.
    "vault": "",
    # This project's folder inside the vault, e.g. "01_MYAPP". Filled in by init.
    "vault_project_dir": "",
    # Files read at session start. `brainkit cost` measures their token load.
    "boot_files": ["CLAUDE.md", "CANON_INDEX.md", "orchestrator/PRIORITIES.md"],
    "rag": {
        # Glob patterns of project files to index, relative to the project root.
        "sources": [
            "*.md",
            "knowledge/**/*.md",
            "docs/**/*.md",
            "journal/entries/*.md",
            "outputs/**/*.md",
            "agents/*/*.md",
            "orchestrator/*.md",
        ],
        "include_vault": True,
        "vault_exclude": ["98_PRIVATE/**", "99_INBOX/**", ".obsidian/**", ".trash/**", "*/_repo/**"],
        "chunk_tokens": 350,
        "overlap_tokens": 50,
        # "off" | "auto" | a model name. auto: the default multilingual model when fastembed is installed.
        "embeddings": "off",
        "top_k": 5,
        # Adds the 3 most relevant paths (not content) to each prompt. No match costs 0 tokens.
        "prompt_hint": True,
        "prompt_hint_min_terms": 2,
        "auto_index_on_start": True,
    },
    "map": {
        "output": "PATHS.md",
        "exclude": [
            ".git/**", ".brainkit/**", "node_modules/**", ".venv/**", "venv/**", "__pycache__/**",
            "*.pyc", ".claude-flow/**", ".swarm/**", "dist/**", "build/**", "vendor/**",
            "*.zip", "*.png", "*.jpg", "*.jpeg", "*.gif", "*.webp", "*.ico", "*.pdf", "*.lock",
            "PATHS.md",
        ],
        # A folder with more files than this is folded into a single line.
        "fold_over": 25,
    },
    "mirror": {"enabled": False, "folders": ["knowledge"]},
    "guard": {
        "enabled": True,
        "max_blocks": 3,
        # Shell commands that count as work (regular expressions). File writes always count.
        "work_commands": [
            r"\bgit\s+(commit|push|merge|rebase|cherry-pick|tag|revert)\b",
            r"\bgh\s+(pr|issue|release)\s+(create|merge|edit|close|comment|review)\b",
            r"\b(deploy|publish)\b",
            r"\b(Copy|Move|Remove|Rename)-Item\b",
            r"\b(rm|mv|cp)\s+-",
        ],
    },
    "routing_table": "orchestrator/ROUTING_TABLE.md",
    "deliver": {"forbidden": [], "forbid_dashes": False},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _native(path: str) -> Path:
    """On Windows, turns a Git Bash / MSYS path (/c/Users/...) into a native path (C:/Users/...)."""
    if os.name == "nt":
        m = re.match(r"^/([A-Za-z])/(.*)$", path)
        if m:
            path = f"{m.group(1).upper()}:/{m.group(2)}"
    return Path(path)


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("BRAINKIT_ROOT")
    if env:
        return _native(env).resolve()
    cur = (start or Path.cwd()).resolve()
    for p in [cur, *cur.parents]:
        if (p / CONFIG_NAME).is_file():
            return p
    cpd = os.environ.get("CLAUDE_PROJECT_DIR")
    if cpd and _native(cpd).is_dir():
        return _native(cpd).resolve()
    return Path(__file__).resolve().parent.parent


class Config:
    def __init__(self, root: Path | None = None):
        self.root = (root or find_root()).resolve()
        self.path = self.root / CONFIG_NAME
        raw = {}
        if self.path.is_file():
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.data = _merge(DEFAULTS, raw)

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    @property
    def state_dir(self) -> Path:
        d = self.root / STATE_DIR
        d.mkdir(parents=True, exist_ok=True)
        gi = d / ".gitignore"
        if not gi.exists():
            gi.write_text("*\n", encoding="utf-8")
        return d

    @property
    def vault(self) -> Path | None:
        v = (self.data.get("vault") or "").strip()
        if not v:
            return None
        p = _native(os.path.expandvars(os.path.expanduser(v)))
        return p if p.is_dir() else None

    @property
    def vault_project(self) -> Path | None:
        v = self.vault
        d = (self.data.get("vault_project_dir") or "").strip()
        if not v or not d:
            return None
        return v / d

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def rel(self, p: Path) -> str:
        try:
            return p.resolve().relative_to(self.root).as_posix()
        except ValueError:
            return p.as_posix()
