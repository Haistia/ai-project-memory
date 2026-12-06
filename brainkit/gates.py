"""Gates: measurable versions of the written rules. All of them work the same way: they measure and
report, they never fix anything silently.

check    structure contract (journal frontmatter, status, output names and locations, department
         skeleton, broken links)
secrets  exposed secrets. The value is never printed: path:line + kind + sha256 prefix
deliver  delivery gate: forbidden names, unfilled templates, local paths, broken encoding, secrets
"""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

from .config import Config
from .textutil import fold, sha256_text, split_frontmatter, strip_code

STATUS = {"pending", "needs_approval", "blocked", "failed", "passed", "completed"}
TERMINAL = {"completed"}
DEPT_FILES = ("AGENT.md", "RULES.md", "MEMORY.md", "HEARTBEAT.md")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", ".brainkit", "__pycache__", ".claude-flow", ".swarm"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".7z", ".exe", ".dll",
              ".so", ".woff", ".woff2", ".ttf", ".mp4", ".mp3", ".sqlite3", ".db", ".pyc"}

SECRET_PATTERNS = [
    ("anthropic_key", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    ("openai_key", r"\bsk-(?:proj-)?(?!ant-)[A-Za-z0-9_\-]{32,}"),
    ("aws_access_key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("github_token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    ("slack_token", r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("google_api_key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("stripe_live", r"\b(?:sk|rk)_live_[0-9a-zA-Z]{20,}"),
    ("private_key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ("jwt", r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    ("telegram_bot", r"\b\d{8,10}:AA[A-Za-z0-9_\-]{33}\b"),
    ("assigned_secret",
     r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b[\"']?\s*[:=]\s*[\"']([^\"'\s]{12,})[\"']"),
]
# Values that look like placeholders are not reported as assigned secrets ("ornek" and "örnek" are
# Turkish for "example").
PLACEHOLDER_HINTS = ("<", "xxx", "example", "your", "changeme", "${", "{{", "ornek", "örnek", "dummy", "test")


def _walk(root: Path, extra_skip: set[str] | None = None):
    skip = SKIP_DIRS | (extra_skip or set())
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if set(p.relative_to(root).parts) & skip:
            continue
        if p.suffix.lower() in BINARY_EXT or p.stat().st_size > 2_000_000:
            continue
        yield p


def _read_text(p: Path) -> str | None:
    try:
        data = p.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------- secrets

def scan_text(text: str) -> list[tuple[int, str, str]]:
    """[(line, kind, sha256_prefix)]. The value itself is never returned."""
    found = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for name, pat in SECRET_PATTERNS:
            for m in re.finditer(pat, line):
                value = m.group(1) if m.groups() and m.group(1) else m.group(0)
                if name == "assigned_secret" and any(h in value.lower() for h in PLACEHOLDER_HINTS):
                    continue
                found.append((lineno, name, sha256_text(value)[:12]))
    return found


def secrets(cfg: Config, targets: list[Path] | None = None) -> tuple[list[str], list[str]]:
    baseline_file = cfg.state_dir / "secret-baseline.txt"
    baseline = set()
    if baseline_file.is_file():
        baseline = {line.strip() for line in baseline_file.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.startswith("#")}
    new, known = [], []
    files: list[Path] = []
    for t in targets or [cfg.root]:
        files += [t] if t.is_file() else list(_walk(t))
    for p in files:
        text = _read_text(p)
        if text is None:
            continue
        for lineno, name, h in scan_text(text):
            row = f"{cfg.rel(p)}:{lineno}  {name}  sha256:{h}"
            (known if h in baseline else new).append(row)
    return new, known


# --------------------------------------------------------------------------- check

def _links(text: str) -> list[str]:
    return re.findall(r"\]\(([^)\s]+)\)", strip_code(text))


def check(cfg: Config) -> list[tuple[str, str, str]]:
    root = cfg.root
    v: list[tuple[str, str, str]] = []
    # C1/C2 journal
    jdir = root / "journal" / "entries"
    if jdir.is_dir():
        for e in sorted(jdir.glob("*.md")):
            if e.name.startswith("_") or e.name == "README.md":
                continue
            fm, _, _ = split_frontmatter(e.read_text(encoding="utf-8", errors="replace"))
            rel = cfg.rel(e)
            if not fm:
                v.append(("C1", rel, "no frontmatter"))
                continue
            for f in ("id", "created_at", "source_agent", "status"):
                if f not in fm:
                    v.append(("C1", rel, f"missing required field: {f}"))
            if fm.get("id") and fm["id"] != e.stem:
                v.append(("C1", rel, f"id does not match the file name: {fm['id']}"))
            st = str(fm.get("status", ""))
            if st and st not in STATUS:
                v.append(("C2", rel, f"invalid status: {st}"))
            elif st and st not in TERMINAL:
                for f in ("next_action", "owner"):
                    if not fm.get(f):
                        v.append(("C2", rel, f"status {st} is not terminal and has no {f}"))
                if st in ("blocked", "failed") and not fm.get("reason"):
                    v.append(("C2", rel, f"status {st} requires a reason"))
    # C4/C5 outputs
    odir = root / "outputs"
    if odir.is_dir():
        for f in sorted(list(odir.rglob("*.md")) + list(odir.rglob("*.html"))):
            if f.name.startswith("_") or f.name in ("README.md", "index.html"):
                continue
            if not re.match(r"^\d{4}-\d{2}-\d{2}_", f.name):
                v.append(("C4", cfg.rel(f), "output name does not start with YYYY-MM-DD_"))
    adir = root / "agents"
    table = root / cfg["routing_table"]
    table_text = fold(table.read_text(encoding="utf-8")) if table.is_file() else ""
    if adir.is_dir():
        for d in sorted(p for p in adir.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))):
            if (d / "outputs").exists():
                v.append(("C5", cfg.rel(d / "outputs"),
                          f"department writes inside its own folder; the right place is outputs/{d.name}/"))
            if d.name == "standard-agent":
                continue
            for f in DEPT_FILES:
                if not (d / f).is_file():
                    v.append(("C6", cfg.rel(d), f"department skeleton incomplete: {f}"))
            if d.name != "orchestrator" and table_text and fold(d.name) not in table_text:
                v.append(("C8", cfg.rel(d), "department is missing from the routing table"))
    # C9 broken relative links, and path references in CANON_INDEX
    md_files = [p for p in _walk(root, {"outputs", "journal", "brainkit"}) if p.suffix == ".md"]
    for p in md_files:
        text = p.read_text(encoding="utf-8", errors="replace")
        for link in _links(text):
            if re.match(r"^[a-z]+:", link) or link.startswith("#"):
                continue
            target = (p.parent / link.split("#", 1)[0]).resolve()
            if link.split("#", 1)[0] and not target.exists():
                v.append(("C9", cfg.rel(p), f"broken link: {link}"))
    canon = root / "CANON_INDEX.md"
    if canon.is_file():
        for ref in re.findall(r"`([^`\s]+)`", canon.read_text(encoding="utf-8")):
            if any(ch in ref for ch in "<>*{}$") or "YYYY" in ref or ("/" not in ref and "." not in ref):
                continue
            if re.search(r"\.(md|py|ps1|json|sh|txt|yml|yaml)$", ref) or ref.endswith("/"):
                if not (root / ref).exists():
                    v.append(("C9", "CANON_INDEX.md", f"referenced path does not exist: {ref}"))
    return v


# --------------------------------------------------------------------------- deliver

# Bracketed placeholders in English and Turkish ("MÜŞTERİ" = client, "İSİM" and "AD" = name).
PLACEHOLDERS = [r"\{\{[^}]+\}\}", r"\bTODO\b", r"\bTBD\b", r"(?i)lorem ipsum",
                r"\[(?:MÜŞTERİ|MUSTERI|CLIENT|İSİM|ISIM|NAME|AD)[^\]]*\]"]
LOCAL_PATHS = [r"[A-Za-z]:\\Users\\", r"[A-Za-z]:/Users/", r"/Users/[^/\s]+/", r"/home/[^/\s]+/"]
DASHES = "[" + chr(0x2013) + chr(0x2014) + "]"  # en and em dash; keeps the characters out of the source
MOJIBAKE = ["Ã§", "Ã¼", "Ã¶", "Ä±", "ÅŸ", "Ä\u009f", "â€"]


def deliver(cfg: Config, target: Path, forbidden: list[str]) -> list[str]:
    names = [f for f in (cfg["deliver"].get("forbidden", []) + forbidden) if f.strip()]
    files = [target] if target.is_file() else list(_walk(target))
    out = []
    for p in files:
        text = _read_text(p)
        if text is None:
            continue
        rel = cfg.rel(p)
        folded = fold(text)
        for n in names:
            if re.search(rf"(?<![a-z0-9]){re.escape(fold(n))}(?![a-z0-9])", folded):
                out.append(f"D1 {rel}: forbidden name present ({n})")
        for lineno, line in enumerate(text.splitlines(), 1):
            for pat in PLACEHOLDERS:
                if re.search(pat, line):
                    out.append(f"D2 {rel}:{lineno}: unfilled template or placeholder")
                    break
            for pat in LOCAL_PATHS:
                if re.search(pat, line):
                    out.append(f"D3 {rel}:{lineno}: local file path")
                    break
            if any(m in line for m in MOJIBAKE):
                out.append(f"D4 {rel}:{lineno}: broken character encoding")
            if cfg["deliver"].get("forbid_dashes") and re.search(DASHES, line):
                out.append(f"D6 {rel}:{lineno}: em or en dash")
        for lineno, name, h in scan_text(text):
            out.append(f"D5 {rel}:{lineno}: secret value ({name}, sha256:{h})")
    return out


def matches_any(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in patterns)
