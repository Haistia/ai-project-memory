# Search (RAG): design and use

Goal: keep the history searchable, and put only the relevant parts into the context for each
question.

## Architecture

```text
Sources                              Query
-------                              -----
*.md at the root                     question
knowledge/, docs/                      -> folding + five-letter stems
journal/entries/                       -> BM25 over SQLite postings
outputs/                               -> [optional] embedding vector, cosine similarity
agents/*/*.md, orchestrator/           -> reciprocal rank fusion
the vault (paths prefixed vault:)      -> path:line + heading + chunk text
```

The index is `.brainkit/rag.sqlite3` with the tables `files`, `chunks`, `postings`, `vectors` and
`meta`. It is derived data: delete it at any time and rebuild it with `index`. It is git-ignored.

## Why SQLite and BM25

- `sqlite3` ships with Python, so nothing has to be installed.
- The inverted index (`postings`) is indexed by term. A query reads only the rows of its own terms;
  the index is never loaded into memory in full. That matters because the prompt hook runs on every
  prompt.
- BM25 parameters: `k1 = 1.2`, `b = 0.75` (the usual defaults).
- SQLite's full-text module (FTS5) is not used: it is not enabled in every SQLite build, and its
  tokenizers do not handle Turkish suffixes. Tokenizing is done in Python.

## Tokenizing

Two steps:

1. **Folding:** case and Turkish diacritics are removed. `GÜVENLİK`, `güvenlik` and `guvenlik` are
   the same term, and the dotted and dotless I fold correctly.
2. **Prefix stemming:** a word longer than five letters is cut to its first five. `kurulum`,
   `kurulumu`, `kurulumda` and `kurulumlar` all become `kurul`; `payment` and `payments` both become
   `payme`. It is crude, but it handles Turkish suffix chains without a dependency. The cost:
   different words that share their first five letters collide (`authentication` and
   `authenticity` both become `authe`). BM25's IDF weighting and multi-term queries reduce the damage.

Stopwords in Turkish and English (ve, ile, bir, bu, the, of, ...) are dropped. After folding, only
`a-z` and `0-9` are kept: other accented letters split words, and text in non-Latin scripts
produces no terms at all.

## Chunking

- Chunks follow headings and paragraphs. Each chunk carries its heading path, for example
  `Payments > Webhook > Signature`.
- Each chunk carries its **line range**. Results come back as `path:start-end`, and the agent reads
  only that range.
- The target size is 350 tokens with 50 tokens of overlap, so context is not cut between two
  chunks. A block far above the target is split hard.
- The frontmatter `name`, `aliases` and `description` are added to the first chunk, so a search by
  alias finds the note.
- Words from the file path become terms too: `knowledge/payment_rules.md` ranks higher for "payment".
- Lines inside code fences are never taken for headings.

## Incremental indexing

- The SHA-256 of every file is stored; unchanged files are skipped.
- The old chunks of a changed file are deleted and new ones are written.
- The chunks of a file deleted from disk are removed.
- With embeddings off, the start hook updates the index for changed files on its own.

`python bin/brainkit.py index --stats` prints the file, chunk and vector counts.

## Embeddings and hybrid search (optional)

```bash
pip install fastembed
```

In `brainkit.json`:

```json
{ "rag": { "embeddings": "auto" } }
```

then run `python bin/brainkit.py index --force`.

- `auto` uses `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (multilingual, small).
  A model name can also be given directly, for example `intfloat/multilingual-e5-large`.
- fastembed runs ONNX models and does not need PyTorch. It downloads the model on first use and
  caches it.
- Results combine the BM25 and vector rankings with reciprocal rank fusion (`k = 60`): BM25 catches
  exact terms, vectors catch paraphrases.
- For the e5 family, the `query:` and `passage:` prefixes are added automatically; e5 models lose
  quality without them.
- With embeddings on, the start hook does not re-index; run `index` yourself after larger changes.

**Status:** this path is covered only by a test with a stub embedder (vector storage, fusion, full
re-index when the model changes). It has not been run against a real fastembed model in this
repository's tests. Compare `search --mode vector` with `search --mode bm25` on your own notes
before you rely on it.

**The model window.** An earlier setup used 512-token chunks with a model whose input window is
128 tokens. The text beyond the window was cut off without an error, so three quarters of each
chunk never reached the vector. Now, with embeddings on, the chunk size shrinks to the model's
window minus 16 tokens, and the index is rebuilt in full when the model or the chunk size changes.

## Usage

```bash
python bin/brainkit.py search "how is the webhook signature verified"
python bin/brainkit.py search "deploy" --source journal --top-k 8
python bin/brainkit.py search "acme pricing" --source vault --full
python bin/brainkit.py search "..." --json          # for scripts
```

`--source` takes the first folder of the path (`knowledge`, `journal`, `outputs`, `agents`, ...),
`root` for files at the project root, or `vault`.

MCP tools (inside Claude Code):

| Tool | Input | Output |
|---|---|---|
| `search` | `query`, `top_k`, `source` | absolute path:line, heading and chunk text (at most 1,400 characters per chunk) |
| `paths` | `query` | matching lines of `PATHS.md` |
| `vault_resolve` | `name` | the canonical note or notes |
| `log` | `topic`, `done`, `out`, `evidence`, `open_items`, `session` | a work-log entry |

## Settings (`rag` in `brainkit.json`)

| Field | Default | Meaning |
|---|---|---|
| `sources` | root `*.md`, knowledge, docs, journal, outputs, agents, orchestrator | Glob patterns to index |
| `include_vault` | `true` | Index the vault as well |
| `vault_exclude` | `98_PRIVATE/**`, `99_INBOX/**`, `.obsidian/**`, `.trash/**`, `*/_repo/**` | Vault paths left out |
| `chunk_tokens`, `overlap_tokens` | 350, 50 | Chunk size |
| `embeddings` | `off` | `off`, `auto` or a model name |
| `top_k` | 5 | Default number of results |
| `prompt_hint` | `true` | Path hint in the prompt hook |
| `prompt_hint_min_terms` | 2 | Distinct query terms a chunk needs before it is hinted |
| `auto_index_on_start` | `true` | Re-index changed files at session start |

## Limits

- Lexical search does not find synonyms ("fee" and "price"). Embeddings address that.
- If unverified drafts (for example a model's draft analysis) sit in the same pool as verified
  knowledge, search mixes them. Keep drafts in a folder outside `sources`.
- `PATHS.md` is not indexed; the `paths` tool searches it, so nothing is counted twice.
