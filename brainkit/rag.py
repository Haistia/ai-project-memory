"""RAG layer: BM25 on SQLite, with optional embeddings (fastembed) and hybrid ranking.

Design notes:
- No required dependency: sqlite3 ships with Python, so search works without `pip install`.
- Text is folded (case and Turkish diacritics) and stemmed by keeping the first five letters, so
  "kurulumu" and "kurulumda" (Turkish suffixes), or "payment" and "payments", map to one term.
- Every chunk carries its line range. Results come back as `path:line`, so the agent reads that
  range instead of the whole file. Most of the token saving comes from this.
- Idempotent: files are tracked by sha256; unchanged files are skipped and the chunks of deleted
  files are removed.
- With embeddings on, the chunk size shrinks to fit the model's input window, so text beyond the
  window is not silently truncated (an earlier setup lost most of each chunk that way).
"""
from __future__ import annotations

import fnmatch
import math
import sqlite3
from array import array
from pathlib import Path

from .config import Config
from .textutil import chunk_markdown, sha256_text, tokenize

# model name -> maximum input tokens (from the model cards)
EMBED_MODELS = {
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": 128,
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": 128,
    "intfloat/multilingual-e5-large": 512,
}
DEFAULT_EMBED = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
K1, B = 1.2, 0.75
RRF_K = 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, hash TEXT, source TEXT, chunks INTEGER);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, source TEXT,
    heading TEXT, start INTEGER, end INTEGER, text TEXT, len INTEGER);
CREATE TABLE IF NOT EXISTS postings(term TEXT, chunk INTEGER, tf INTEGER);
CREATE TABLE IF NOT EXISTS vectors(chunk INTEGER PRIMARY KEY, data BLOB);
CREATE INDEX IF NOT EXISTS ix_post_term ON postings(term);
CREATE INDEX IF NOT EXISTS ix_post_chunk ON postings(chunk);
CREATE INDEX IF NOT EXISTS ix_chunk_path ON chunks(path);
"""


# --------------------------------------------------------------------------- embeddings (optional)

def embed_model_name(cfg: Config) -> str | None:
    mode = str(cfg["rag"].get("embeddings") or "off").strip()
    if mode.lower() in ("off", "false", "none", ""):
        return None
    name = DEFAULT_EMBED if mode.lower() == "auto" else mode
    try:
        import fastembed  # noqa: F401
    except ImportError:
        if mode.lower() == "auto":
            return None
        raise SystemExit("embeddings are enabled but fastembed is not installed: pip install fastembed")
    return name


_EMBEDDERS: dict = {}


def _embedder(name: str):
    if name not in _EMBEDDERS:
        from fastembed import TextEmbedding

        _EMBEDDERS[name] = TextEmbedding(model_name=name)
    return _EMBEDDERS[name]


def _prefix(name: str, texts: list[str], kind: str) -> list[str]:
    # The e5 family loses noticeable quality without the "query:" / "passage:" prefixes.
    return [f"{kind}: {t}" for t in texts] if "e5" in name.lower() else texts


def embed_passages(name: str, texts: list[str]) -> list[list[float]]:
    return [list(map(float, v)) for v in _embedder(name).embed(_prefix(name, texts, "passage"))]


def embed_query(name: str, text: str) -> list[float]:
    return list(map(float, next(iter(_embedder(name).query_embed(_prefix(name, [text], "query"))))))


# --------------------------------------------------------------------------- helpers

def db_path(cfg: Config) -> Path:
    return cfg.state_dir / "rag.sqlite3"


def connect(cfg: Config) -> sqlite3.Connection:
    con = sqlite3.connect(str(db_path(cfg)))
    con.executescript(SCHEMA)
    return con


def _meta(con, key, default=None):
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def _set_meta(con, key, value) -> None:
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, str(value)))


def _excluded(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in patterns)


def discover(cfg: Config) -> dict[str, tuple[Path, str]]:
    """{shown_path: (absolute_path, source_label)}. Vault files are returned with a 'vault:' prefix."""
    out: dict[str, tuple[Path, str]] = {}
    skip = [".brainkit/**", ".git/**", "node_modules/**", ".venv/**", cfg["map"]["output"]]
    for pattern in cfg["rag"]["sources"]:
        for p in sorted(cfg.root.glob(pattern)):
            if not p.is_file():
                continue
            rel = cfg.rel(p)
            if _excluded(rel, skip):
                continue
            label = rel.split("/", 1)[0] if "/" in rel else "root"
            out.setdefault(rel, (p, label))
    vault = cfg.vault
    if cfg["rag"].get("include_vault") and vault:
        excl = cfg["rag"].get("vault_exclude", [])
        for p in sorted(vault.rglob("*.md")):
            rel = p.relative_to(vault).as_posix()
            if _excluded(rel, excl):
                continue
            out[f"vault:{rel}"] = (p, "vault")
    return out


def resolve_path(cfg: Config, shown: str) -> Path:
    if shown.startswith("vault:") and cfg.vault:
        return cfg.vault / shown[len("vault:"):]
    return cfg.root / shown


def _delete_file(con, shown: str) -> None:
    ids = [r[0] for r in con.execute("SELECT id FROM chunks WHERE path=?", (shown,))]
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        marks = ",".join("?" * len(part))
        con.execute(f"DELETE FROM postings WHERE chunk IN ({marks})", part)
        con.execute(f"DELETE FROM vectors WHERE chunk IN ({marks})", part)
    con.execute("DELETE FROM chunks WHERE path=?", (shown,))
    con.execute("DELETE FROM files WHERE path=?", (shown,))


def chunk_tokens(cfg: Config, model: str | None) -> int:
    want = int(cfg["rag"].get("chunk_tokens", 350))
    if model:
        want = min(want, EMBED_MODELS.get(model, 128) - 16)
    return max(32, want)


# --------------------------------------------------------------------------- indexing

def index(cfg: Config, force: bool = False, use_embeddings: bool = True) -> dict:
    model = embed_model_name(cfg) if use_embeddings else None
    con = connect(cfg)
    ctoks = chunk_tokens(cfg, model)
    signature = f"chunk={ctoks};overlap={cfg['rag'].get('overlap_tokens', 50)};embed={model or 'off'}"
    old_sig = _meta(con, "signature")
    if use_embeddings and old_sig and old_sig != signature:
        force = True  # chunk size or model changed: rebuild the whole index
    if force:
        con.executescript("DELETE FROM postings; DELETE FROM vectors; DELETE FROM chunks; DELETE FROM files;")
    target_chars = ctoks * 4
    overlap_chars = int(cfg["rag"].get("overlap_tokens", 50)) * 4

    known = {r[0]: r[1] for r in con.execute("SELECT path, hash FROM files")}
    found = discover(cfg)
    indexed = skipped = 0
    for shown, (p, label) in found.items():
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        digest = sha256_text(text)
        if known.get(shown) == digest:
            skipped += 1
            continue
        _delete_file(con, shown)
        pieces = chunk_markdown(text, target_chars, overlap_chars)
        new_ids, docs = [], []
        path_terms = tokenize(shown.replace("vault:", "").replace("/", " ").replace("_", " ").replace("-", " "))
        for c in pieces:
            terms = tokenize(c["text"]) + tokenize(c["heading"]) + path_terms
            cur = con.execute(
                "INSERT INTO chunks(path, source, heading, start, end, text, len) VALUES(?,?,?,?,?,?,?)",
                (shown, label, c["heading"], c["start"], c["end"], c["text"], max(1, len(terms))),
            )
            cid = cur.lastrowid
            tf: dict[str, int] = {}
            for t in terms:
                tf[t] = tf.get(t, 0) + 1
            con.executemany("INSERT INTO postings(term, chunk, tf) VALUES(?,?,?)", [(t, cid, n) for t, n in tf.items()])
            new_ids.append(cid)
            docs.append(c["text"])
        if model and docs:
            for cid, vec in zip(new_ids, embed_passages(model, docs)):
                con.execute("INSERT OR REPLACE INTO vectors(chunk, data) VALUES(?, ?)", (cid, array("f", vec).tobytes()))
        con.execute("INSERT OR REPLACE INTO files(path, hash, source, chunks) VALUES(?,?,?,?)",
                    (shown, digest, label, len(pieces)))
        indexed += 1

    pruned = 0
    for shown in [s for s in known if s not in found]:
        _delete_file(con, shown)
        pruned += 1
    if use_embeddings or not old_sig:
        _set_meta(con, "signature", signature)
    con.commit()
    files, chunks = con.execute("SELECT COUNT(*), COALESCE(SUM(chunks),0) FROM files").fetchone()
    con.close()
    return {"indexed": indexed, "skipped": skipped, "pruned": pruned, "files": files, "chunks": chunks,
            "embeddings": model or "off", "chunk_tokens": ctoks}


def stats(cfg: Config) -> dict:
    con = connect(cfg)
    files, chunks = con.execute("SELECT COUNT(*), COALESCE(SUM(chunks),0) FROM files").fetchone()
    vecs = con.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
    chars = con.execute("SELECT COALESCE(SUM(LENGTH(text)),0) FROM chunks").fetchone()[0]
    by_src = dict(con.execute("SELECT source, COUNT(*) FROM files GROUP BY source").fetchall())
    sig = _meta(con, "signature", "")
    con.close()
    return {"files": files, "chunks": chunks, "vectors": vecs, "chars": chars, "by_source": by_src, "signature": sig}


# --------------------------------------------------------------------------- search

def _bm25(con, terms: list[str]) -> dict[int, tuple[float, int]]:
    """{chunk_id: (score, number_of_distinct_matched_terms)}"""
    n, avgdl = con.execute("SELECT COUNT(*), COALESCE(AVG(len),1) FROM chunks").fetchone()
    if not n:
        return {}
    scores: dict[int, list] = {}
    lens: dict[int, int] = {}
    for term in dict.fromkeys(terms):
        rows = con.execute("SELECT chunk, tf FROM postings WHERE term=?", (term,)).fetchall()
        if not rows:
            continue
        df = len(rows)
        idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
        missing = [cid for cid, _ in rows if cid not in lens]
        for i in range(0, len(missing), 500):
            part = missing[i:i + 500]
            marks = ",".join("?" * len(part))
            lens.update(con.execute(f"SELECT id, len FROM chunks WHERE id IN ({marks})", part).fetchall())
        for cid, tf in rows:
            dl = lens.get(cid, avgdl)
            s = idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl / avgdl))
            acc = scores.setdefault(cid, [0.0, 0])
            acc[0] += s
            acc[1] += 1
    return {cid: (v[0], v[1]) for cid, v in scores.items()}


def _vector_rank(con, model: str, query: str, limit: int) -> list[int]:
    rows = con.execute("SELECT chunk, data FROM vectors").fetchall()
    if not rows:
        return []
    q = embed_query(model, query)
    try:
        import numpy as np

        mat = np.frombuffer(b"".join(r[1] for r in rows), dtype=np.float32).reshape(len(rows), -1)
        qv = np.asarray(q, dtype=np.float32)
        sims = mat @ qv / (np.linalg.norm(mat, axis=1) * np.linalg.norm(qv) + 1e-9)
        order = np.argsort(-sims)[:limit]
        return [rows[i][0] for i in order]
    except ImportError:
        qn = math.sqrt(sum(x * x for x in q)) or 1.0
        scored = []
        for cid, blob in rows:
            v = array("f")
            v.frombytes(blob)
            vn = math.sqrt(sum(x * x for x in v)) or 1.0
            scored.append((sum(a * b for a, b in zip(q, v)) / (qn * vn), cid))
        scored.sort(reverse=True)
        return [cid for _, cid in scored[:limit]]


def search(cfg: Config, query: str, top_k: int | None = None, source: str | None = None,
           mode: str = "auto", min_terms: int = 1) -> list[dict]:
    """mode: auto (hybrid when vectors exist) | bm25 | vector. Result: path, line range, heading, score, text."""
    top_k = top_k or int(cfg["rag"].get("top_k", 5))
    if not db_path(cfg).exists():
        return []
    con = connect(cfg)
    terms = tokenize(query)
    bm = _bm25(con, terms) if mode in ("auto", "bm25") else {}
    bm = {cid: v for cid, v in bm.items() if v[1] >= min_terms}
    bm_rank = [cid for cid, _ in sorted(bm.items(), key=lambda kv: -kv[1][0])][:50]

    vec_rank: list[int] = []
    model = None
    if mode in ("auto", "vector") and con.execute("SELECT 1 FROM vectors LIMIT 1").fetchone():
        try:
            model = embed_model_name(cfg)
        except SystemExit:
            model = None
        if model:
            vec_rank = _vector_rank(con, model, query, 50)

    if vec_rank:
        fused: dict[int, float] = {}
        for rank_list in (bm_rank, vec_rank):
            for r, cid in enumerate(rank_list):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + r + 1)
        order = sorted(fused, key=lambda c: -fused[c])
        score_of = fused
    else:
        order = bm_rank
        score_of = {cid: bm[cid][0] for cid in bm_rank}

    out: list[dict] = []
    for cid in order:
        row = con.execute("SELECT path, source, heading, start, end, text FROM chunks WHERE id=?", (cid,)).fetchone()
        if not row:
            continue
        path, src, heading, start, end, text = row
        if source and src != source:
            continue
        out.append({
            "path": path,
            "abs": str(resolve_path(cfg, path)),
            "source": src,
            "heading": heading,
            "start": start,
            "end": end,
            "score": round(float(score_of.get(cid, 0.0)), 4),
            "matched_terms": bm.get(cid, (0, 0))[1],
            "text": text,
        })
        if len(out) >= top_k:
            break
    con.close()
    return out


def format_hits(hits: list[dict], with_text: bool = False, width: int = 220) -> str:
    if not hits:
        return "(no results; the index may be empty: brainkit index)"
    lines = []
    for i, h in enumerate(hits, 1):
        head = f" > {h['heading']}" if h["heading"] else ""
        lines.append(f"[{i}] {h['path']}:{h['start']}-{h['end']}{head}  (score {h['score']})")
        body = " ".join(h["text"].split())
        lines.append("    " + (body if with_text else body[:width]))
    return "\n".join(lines)
