"""Obsidian vault: registry and alias tables, link checks, new notes, work log.

The vault is a plain markdown folder that Obsidian opens as it is. brainkit manages it without
Obsidian, whether Obsidian is open or not. Sync works in both directions:
- Vault to agent: the session-start hook puts the board and the latest work-log entries into
  context, RAG indexes the vault too, and `vault resolve` finds a note by alias.
- Agent to vault: a work-log entry is written when work is done (the stop hook enforces it), new
  entities are created with `vault new`, and `vault sync` rebuilds the registry, alias and index blocks.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
from pathlib import Path

from .config import Config
from .textutil import as_list, fold, sha256_text, slugify, split_frontmatter, strip_code

SKIP_DIRS = {".obsidian", ".trash", "98_PRIVATE", ".git"}
MIRROR_DIR = "_repo"
WIKILINK = re.compile(r"!?\[\[([^\]\|#\^]+)(?:[#\^][^\]\|]*)?(?:\|[^\]]*)?\]\]")

# type -> (folder, shared across projects, section headings)
TYPES: dict[str, tuple[str, bool, list[str]]] = {
    "client": ("CLIENTS", False, ["Summary", "Scope", "Preferences", "Decisions", "Known Issues", "Next Actions", "Related"]),
    "project": ("PROJECTS", False, ["Summary", "Repository / Paths", "Status", "Known Issues", "Next Actions", "Related"]),
    "decision": ("DECISIONS", False, ["Context", "Decision", "Alternatives", "Consequences", "Related"]),
    "dev": ("DEVELOPMENT", False, ["Repository / Paths", "Stack", "Architecture", "APIs", "Known Issues", "Next Actions", "Related"]),
    "infra": ("INFRASTRUCTURE", False, ["Summary", "Hosting", "DNS / CDN", "Access (where credentials live, never values)",
                                        "Known Issues", "Related"]),
    "communication": ("COMMUNICATIONS", False, ["Summary", "Requests", "Commitments", "Related"]),
    "sop": ("90_SHARED_KNOWLEDGE/SOP", True, ["Situation", "Do", "Do not", "Evidence", "Related"]),
    "research": ("90_SHARED_KNOWLEDGE/RESEARCH", True, ["Question", "Findings", "Sources", "Limits", "Related"]),
    "kb": ("90_SHARED_KNOWLEDGE/KB", True, ["Summary", "How to use", "Related"]),
}


# --------------------------------------------------------------------------- reading

class Note:
    __slots__ = ("path", "rel", "fm", "body", "text")

    def __init__(self, path: Path, rel: str, text: str):
        self.path, self.rel, self.text = path, rel, text
        self.fm, self.body, _ = split_frontmatter(text)

    @property
    def id(self) -> str:
        return str(self.fm.get("id") or "").strip()

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def top(self) -> str:
        return self.rel.split("/", 1)[0] if "/" in self.rel else ""


def iter_notes(vault: Path, include_mirror: bool = False) -> list[Note]:
    notes = []
    for p in sorted(vault.rglob("*.md")):
        parts = p.relative_to(vault).parts
        if any(x in SKIP_DIRS for x in parts):
            continue
        if not include_mirror and MIRROR_DIR in parts:
            continue
        rel = p.relative_to(vault).as_posix()
        notes.append(Note(p, rel, p.read_text(encoding="utf-8", errors="replace")))
    return notes


def link_for(n: Note) -> str:
    # Used inside tables: the alias separator is escaped, otherwise it splits the table column.
    return f"[[{n.stem}]]" if n.stem == n.id else f"[[{n.rel[:-3]}\\|{n.id or n.stem}]]"


# --------------------------------------------------------------------------- generated blocks

def replace_block(text: str, name: str, content: str) -> str:
    begin, end = f"<!-- brainkit:begin {name} -->", f"<!-- brainkit:end {name} -->"
    block = f"{begin}\n{content.rstrip()}\n{end}"
    if begin in text and end in text:
        pre = text.split(begin, 1)[0]
        post = text.split(end, 1)[1]
        return pre + block + post
    return text.rstrip() + "\n\n" + block + "\n"


def _cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def registry_block(notes: list[Note]) -> str:
    rows = sorted((n for n in notes if n.id), key=lambda n: (n.top, str(n.fm.get("entity_type", "")), n.id))
    out = [f"Notes with an id: {len(rows)}. Sorted by folder, type, id.", "",
           "| ID | Name | Folder | Type | Aliases | File |", "|---|---|---|---|---|---|"]
    for n in rows:
        out.append("| " + " | ".join([
            _cell(n.id), _cell(n.fm.get("name", "")), _cell(n.top or "root"),
            _cell(n.fm.get("entity_type", "")), _cell(", ".join(as_list(n.fm.get("aliases")))), link_for(n),
        ]) + " |")
    return "\n".join(out)


def alias_map(notes: list[Note]) -> tuple[dict[str, list], list[str]]:
    """{folded_name: [(shown_name, note)]}, clash lines"""
    amap: dict[str, list] = {}
    for n in notes:
        if not n.id:
            continue
        names = [n.id] + as_list(n.fm.get("name")) + as_list(n.fm.get("aliases"))
        for a in dict.fromkeys(names):
            key = fold(a).strip()
            if not key:
                continue
            bucket = amap.setdefault(key, [])
            if all(x[1].id != n.id for x in bucket):
                bucket.append((a, n))
    clashes = [f"`{v[0][0]}` -> " + ", ".join(x[1].id for x in v) for v in amap.values() if len(v) > 1]
    return amap, clashes


def routing_block(notes: list[Note]) -> str:
    amap, clashes = alias_map(notes)
    out = ["Look up a name here first. Source: each note's `name` and `aliases` fields.", "",
           "| Alias | Canonical note |", "|---|---|"]
    for key in sorted(amap):
        for shown, n in amap[key]:
            if shown == n.id:
                continue
            out.append(f"| {_cell(shown)} | {link_for(n)} |")
    if clashes:
        out += ["", "**Clashes (one name points to two notes; fix them):**", ""] + [f"- {c}" for c in clashes]
    return "\n".join(out)


def index_block(vault: Path, notes: list[Note]) -> str:
    tops: dict[str, dict[str, int]] = {}
    for n in notes:
        if n.id:
            t = tops.setdefault(n.top or "root", {})
            et = str(n.fm.get("entity_type") or "?")
            t[et] = t.get(et, 0) + 1
    out = ["| Folder | Notes | Types | Open items |", "|---|---|---|---|"]
    for top in sorted(tops):
        types = tops[top]
        board = vault / top / "OPEN_ITEMS.md"
        open_n = ""
        if board.is_file():
            open_n = str(len(re.findall(r"^\s*- \[ \]", board.read_text(encoding="utf-8", errors="replace"), re.M)))
        idx = vault / top / "INDEX.md"
        name = f"[[{top}/INDEX\\|{top}]]" if idx.is_file() else top
        out.append(f"| {name} | {sum(types.values())} | "
                   + ", ".join(f"{k} {v}" for k, v in sorted(types.items())) + f" | {open_n} |")
    return "\n".join(out)


# --------------------------------------------------------------------------- checks

def check(vault: Path, notes: list[Note], style_dashes: bool = False) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    ids: dict[str, str] = {}
    for n in notes:
        if n.id:
            if n.id in ids:
                errors.append(f"same id in two files: {n.id} ({ids[n.id]}, {n.rel})")
            ids[n.id] = n.rel
            if (n.stem != n.id and n.path.name not in ("INDEX.md", "OPEN_ITEMS.md") and n.top != "00_SYSTEM"
                    and "/LOG/" not in f"/{n.rel}"):
                warnings.append(f"file name differs from id: {n.rel} (id {n.id})")
        elif n.path.name != "README.md":
            warnings.append(f"note without an id: {n.rel}")
        if style_dashes and re.search("[\u2013\u2014]", n.text):
            warnings.append(f"em or en dash: {n.rel}")

    stems = {p.stem.lower() for p in vault.rglob("*.md") if not (set(p.relative_to(vault).parts) & SKIP_DIRS)}
    rels = {p.relative_to(vault).as_posix()[:-3].lower() for p in vault.rglob("*.md")}
    others = {p.name.lower() for p in vault.rglob("*") if p.is_file() and p.suffix.lower() != ".md"}
    for n in notes:
        for target in WIKILINK.findall(strip_code(n.text)):
            t = target.strip().rstrip("\\").replace("\\", "/")
            tl = t.lower()
            if tl.endswith(".md"):
                tl = tl[:-3]
            ok = tl in stems or tl in rels or any(r.endswith("/" + tl) for r in rels) or tl.split("/")[-1] in others
            if not ok:
                errors.append(f"broken link: {n.rel} -> [[{t}]]")
    _, clashes = alias_map(notes)
    errors += [f"alias clash: {c}" for c in clashes]
    return errors, warnings


# --------------------------------------------------------------------------- mirror (repo to vault)

def mirror(cfg: Config) -> dict:
    """Copies selected repo folders into the vault as read-only notes. The repo stays the source."""
    proj = cfg.vault_project
    if not proj or not cfg["mirror"].get("enabled"):
        return {"mirrored": 0, "removed": 0}
    dest_root = proj / MIRROR_DIR
    wanted: set[str] = set()
    written = 0
    for folder in cfg["mirror"].get("folders", []):
        for src in sorted((cfg.root / folder).rglob("*.md")):
            rel = cfg.rel(src)
            wanted.add(rel)
            body = src.read_text(encoding="utf-8", errors="replace")
            digest = sha256_text(body)
            dest = dest_root / rel
            if dest.is_file() and f"source_hash: {digest}" in dest.read_text(encoding="utf-8", errors="replace")[:400]:
                continue
            _, inner, _ = split_frontmatter(body)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(
                f"---\nbrainkit_mirror: {rel}\nsource_hash: {digest}\n---\n\n"
                f"> GENERATED: copy of `{rel}` from the repository. Edit it in the repository; "
                f"`brainkit vault sync` refreshes this note.\n\n{inner.lstrip()}",
                encoding="utf-8",
            )
            written += 1
    removed = 0
    if dest_root.is_dir():
        for p in dest_root.rglob("*.md"):
            head = p.read_text(encoding="utf-8", errors="replace")[:300]
            m = re.search(r"brainkit_mirror: (.+)", head)
            if m and m.group(1).strip() not in wanted:
                p.unlink()
                removed += 1
    return {"mirrored": written, "removed": removed}


# --------------------------------------------------------------------------- sync

def sync(cfg: Config, write: bool = True, style_dashes: bool = False) -> dict:
    vault = cfg.vault
    if not vault:
        raise SystemExit("no vault path, or the folder does not exist: check the 'vault' field in brainkit.json")
    mres = mirror(cfg) if write else {"mirrored": 0, "removed": 0}
    notes = iter_notes(vault)
    errors, warnings = check(vault, notes, style_dashes)
    changed = []
    if write:
        sysdir = vault / "00_SYSTEM"
        sysdir.mkdir(exist_ok=True)
        today = dt.date.today().isoformat()
        for fname, block, builder in (
            ("ENTITY_REGISTRY.md", "registry", lambda: registry_block(notes)),
            ("ROUTING_TABLE.md", "routing", lambda: routing_block(notes)),
            ("INDEX.md", "index", lambda: index_block(vault, notes)),
        ):
            p = sysdir / fname
            old = p.read_text(encoding="utf-8") if p.is_file() else f"# {fname[:-3]}\n"
            new = replace_block(old, block, builder())
            new = re.sub(r"^updated: .*$", f"updated: {today}", new, count=1, flags=re.M)
            if new != old:
                p.write_text(new, encoding="utf-8")
                changed.append(f"00_SYSTEM/{fname}")
    return {"notes": len(notes), "with_id": sum(1 for n in notes if n.id), "errors": errors,
            "warnings": warnings, "changed": changed, **mres}


# --------------------------------------------------------------------------- writing

def next_number(folder: Path, etype: str) -> int:
    best = 0
    if folder.is_dir():
        for p in folder.glob(f"{etype}-*.md"):
            m = re.match(rf"^{re.escape(etype)}-(\d+)-", p.name)
            if m:
                best = max(best, int(m.group(1)))
    return best + 1


def new_note(cfg: Config, etype: str, name: str, aliases: list[str] | None = None) -> Path:
    if etype not in TYPES:
        raise SystemExit(f"unknown type: {etype}. Options: {', '.join(TYPES)}")
    vault = cfg.vault
    if not vault:
        raise SystemExit("no vault: run brainkit init --vault <path> first")
    folder_name, shared, sections = TYPES[etype]
    base = vault if shared else cfg.vault_project
    if base is None:
        raise SystemExit("this project has no vault folder: set 'vault_project_dir' in brainkit.json")
    folder = base / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    nid = f"{etype}-{next_number(folder, etype):03d}-{slugify(name)}"
    alias_txt = ", ".join(aliases or [])
    body = "\n\n".join(f"## {s}\n\nNo evidence yet." if s != "Related" else f"## {s}\n" for s in sections)
    text = (
        f"---\nid: {nid}\nentity_type: {etype}\nname: {name}\n"
        + ("" if shared else f"organization: {cfg['project']}\n")
        + f"status: active\naliases: [{alias_txt}]\nupdated: {dt.date.today().isoformat()}\n---\n\n"
        f"# {name}\n\n{body}\n"
    )
    path = folder / f"{nid}.md"
    path.write_text(text, encoding="utf-8")
    return path


def log_path(cfg: Config, day: dt.date | None = None) -> Path | None:
    proj = cfg.vault_project
    if not proj:
        return None
    day = day or dt.date.today()
    return proj / "LOG" / f"{day:%Y-%m}.md"


def add_log(cfg: Config, topic: str, done: str, out: str = "none", evidence: str = "", open_items: str = "unchanged",
            session: str = "") -> Path:
    p = log_path(cfg)
    if p is None:
        raise SystemExit("no vault or project folder configured")
    now = dt.datetime.now()
    if not p.is_file():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            f"---\nid: log-{now:%Y-%m}-{slugify(cfg['project'])}_worklog\nentity_type: log\n"
            f"name: {cfg['project']} work log {now:%Y-%m}\nupdated: {now:%Y-%m-%d}\n---\n\n"
            f"# Work log {now:%Y-%m}\n\nNewest entry first. Every session that does work adds an entry before it closes.\n",
            encoding="utf-8",
        )
    entry = (
        f"### {now:%Y-%m-%d %H:%M} | {topic} | session {session[:8] or 'manual'}\n"
        f"- Done: {done}\n- Outbound: {out}\n- Evidence: {evidence or 'none'}\n- Open items: {open_items}\n"
    )
    text = p.read_text(encoding="utf-8")
    idx = text.find("\n### ")
    text = (text[: idx + 1] + entry + "\n" + text[idx + 1:]) if idx >= 0 else (text.rstrip() + "\n\n" + entry)
    text = re.sub(r"^updated: .*$", f"updated: {now:%Y-%m-%d}", text, count=1, flags=re.M)
    p.write_text(text, encoding="utf-8")
    return p


def resolve(cfg: Config, name: str) -> list[dict]:
    vault = cfg.vault
    if not vault:
        return []
    notes = iter_notes(vault)
    amap, _ = alias_map(notes)
    key = fold(name).strip()
    hits = amap.get(key, [])
    if not hits:  # no exact match: fall back to a substring match
        hits = [x for k, v in amap.items() if key and key in k for x in v]
    seen, out = set(), []
    for shown, n in hits:
        if n.id in seen:
            continue
        seen.add(n.id)
        out.append({"id": n.id, "name": n.fm.get("name", ""), "path": str(n.path), "rel": n.rel,
                    "type": n.fm.get("entity_type", ""), "matched": shown})
    return out[:10]


def install_template(template: Path, vault: Path, project: str) -> tuple[Path, list[str]]:
    """Creates the vault from the template if it is missing; otherwise adds only missing system files
    and a new project folder."""
    created: list[str] = []
    vault.mkdir(parents=True, exist_ok=True)
    for src in template.rglob("*"):
        rel = src.relative_to(template)
        if rel.parts[0] == "01_PROJECT":
            continue
        dest = vault / rel
        if src.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        elif not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            created.append(rel.as_posix())
    slug = slugify(project).upper()
    existing = [p for p in vault.iterdir() if p.is_dir() and re.match(r"^\d\d_", p.name)]
    for p in existing:
        if p.name[3:] == slug:
            return p, created
    used = {int(p.name[:2]) for p in existing}
    num = next(i for i in range(1, 90) if i not in used)
    proj_dir = vault / f"{num:02d}_{slug}"
    for src in (template / "01_PROJECT").rglob("*"):
        rel = Path(src.relative_to(template / "01_PROJECT").as_posix().replace("{{SLUG}}", slugify(project)))
        dest = proj_dir / rel
        if src.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = (src.read_text(encoding="utf-8").replace("{{PROJECT}}", project)
                .replace("{{SLUG}}", slugify(project)).replace("{{TODAY}}", dt.date.today().isoformat()))
        dest.write_text(text, encoding="utf-8")
        created.append(f"{proj_dir.name}/{rel.as_posix()}")
    return proj_dir, created
