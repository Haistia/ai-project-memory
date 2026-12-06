"""Shared text helpers: Turkish-aware folding, tokenizing, frontmatter and markdown chunking."""
from __future__ import annotations

import hashlib
import re

# Removes case and diacritic differences: "Güvenlik", "GUVENLIK" and "güvenlik" map to one form.
_FOLD = str.maketrans("çğıöşüâîûÇĞIÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")

STOPWORDS = {
    # Turkish (folded form)
    "ve", "ile", "bir", "bu", "su", "da", "de", "mi", "mu", "ne", "icin", "gibi", "ama", "veya",
    "ya", "ki", "o", "cok", "daha", "en", "her", "olan", "olarak", "ise", "hem", "kadar", "sonra",
    "once", "nasil", "neden", "nerede", "hangi", "misin", "bana", "beni", "ben",
    "sen", "biz", "siz", "onu", "bunu", "sunu", "icinde", "uzerinde", "gore",
    # English
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "for", "on", "with", "it", "this",
    "that", "be", "are", "as", "at", "by", "from", "how", "what", "why", "where", "which",
}

STEM_LEN = 5  # keep the first 5 letters: "kurulum", "kurulumu", "kurulumda" share one stem


def fold(text: str) -> str:
    return text.replace("İ", "i").translate(_FOLD).lower()


def tokenize(text: str, stem: bool = True) -> list[str]:
    """Folded tokens without stopwords, cut to the first 5 letters."""
    out = []
    for tok in re.findall(r"[a-z0-9]+", fold(text)):
        if tok in STOPWORDS or len(tok) < 2:
            continue
        out.append(tok[:STEM_LEN] if stem and len(tok) > STEM_LEN else tok)
    return out


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def est_tokens(text: str) -> int:
    """Rough token estimate: 4 characters = 1 token. Turkish text usually needs somewhat more."""
    return (len(text) + 3) // 4


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", fold(name)).strip("_")
    return s or "untitled"


# --------------------------------------------------------------------------- frontmatter

def split_frontmatter(text: str) -> tuple[dict, str, int]:
    """(fields, body, 1-based line number where the body starts). Reads a simple YAML subset."""
    if not text.startswith("---"):
        return {}, text, 1
    lines = text.splitlines()
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        return {}, text, 1
    fm = parse_simple_yaml(lines[1:end])
    body = "\n".join(lines[end + 1:])
    return fm, body, end + 2


def _scalar(v: str):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        if not inner:
            return []
        return [_scalar(x) for x in _split_list(inner)]
    if v in ("null", "~", ""):
        return None if v != "" else ""
    return v


def _split_list(inner: str) -> list[str]:
    items, buf, quote = [], "", None
    for ch in inner:
        if quote:
            buf += ch
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf += ch
        elif ch == ",":
            items.append(buf)
            buf = ""
        else:
            buf += ch
    if buf.strip():
        items.append(buf)
    return [x.strip() for x in items]


def parse_simple_yaml(lines: list[str]) -> dict:
    data: dict = {}
    key = None
    for raw in lines:
        line = raw.split(" #", 1)[0].rstrip() if " #" in raw and not raw.strip().startswith("-") else raw.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z0-9_\-]+):\s*(.*)$", line)
        if m and not raw.startswith((" ", "\t")):
            key = m.group(1)
            val = m.group(2)
            data[key] = _scalar(val) if val.strip() else []
            continue
        m = re.match(r"^\s*-\s+(.*)$", line)
        if m and key is not None:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(_scalar(m.group(1)))
    return data


def as_list(v) -> list[str]:
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    return [str(v)]


# --------------------------------------------------------------------------- chunking

def chunk_markdown(text: str, target_chars: int, overlap_chars: int = 200) -> list[dict]:
    """Chunks that respect headings and paragraphs. Each chunk carries its line range, so search
    results come back as `path:line` and the agent reads only that range."""
    fm, body, body_start = split_frontmatter(text)
    lines = body.splitlines()
    chunks: list[dict] = []
    heads: list[str] = []
    buf: list[str] = []
    buf_start = body_start
    in_code = False

    def heading_path() -> str:
        return " > ".join(h for h in heads if h)

    def flush(end_line: int) -> None:
        nonlocal buf
        content = "\n".join(buf).strip()
        if content:
            chunks.append({"text": content, "heading": heading_path(), "start": buf_start, "end": end_line})
        buf = []

    for idx, raw in enumerate(lines):
        lineno = body_start + idx
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_code = not in_code
        m = None if in_code else re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush(lineno - 1)
            level = len(m.group(1))
            heads[:] = heads[: level - 1] + [""] * max(0, level - 1 - len(heads))
            heads[level - 1:] = [m.group(2).strip()]
            buf_start = lineno
            buf.append(raw)
            continue
        size = sum(len(x) + 1 for x in buf)
        if size + len(raw) > target_chars and buf and not stripped == "":
            tail = "\n".join(buf)[-overlap_chars:] if overlap_chars else ""
            flush(lineno - 1)
            buf = [tail] if tail.strip() else []
            buf_start = lineno
        if not buf:
            buf_start = lineno
        buf.append(raw)
    flush(body_start + len(lines) - 1)

    # A piece far over the target is split hard, so an embedding model's window never truncates it silently.
    out: list[dict] = []
    for c in chunks:
        if len(c["text"]) <= target_chars * 1.5:
            out.append(c)
            continue
        step = max(1, target_chars - overlap_chars)
        for i in range(0, len(c["text"]), step):
            out.append({**c, "text": c["text"][i:i + target_chars]})
    if fm and out:
        # The frontmatter name, aliases and description go into the first chunk, so a search by alias works.
        extra = " ".join(as_list(fm.get("name")) + as_list(fm.get("aliases")) + as_list(fm.get("description")))
        if extra:
            out[0] = {**out[0], "text": extra + "\n" + out[0]["text"]}
    return out


def strip_code(text: str) -> str:
    """Removes fenced and inline code, so the link check does not report example code as broken links."""
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "", text)
