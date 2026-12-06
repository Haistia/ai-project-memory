"""brainkit: a project brain for Claude Code.

Keeps memory between sessions in an Obsidian-style markdown vault, answers content questions from
a local search index that returns `path:line` ranges, and keeps the per-session context small.

The core uses only the Python standard library. Embeddings are optional: with
`pip install fastembed` and `rag.embeddings` set in brainkit.json, search becomes hybrid.
"""

__version__ = "1.0.0"
