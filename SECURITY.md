# Security

## What brainkit runs

brainkit's core contains no network code, opens no ports and runs no background service. Every
entry point is a short-lived local Python process, started by you or by Claude Code, with your
user's permissions. The only network access is optional: if you turn on embeddings, fastembed
downloads its model on first use.

| Entry point | Started by | Reads | Writes |
|---|---|---|---|
| `hook start` (SessionStart) | Claude Code | `brainkit.json`; the age of `PATHS.md`; the search index; with embeddings off, the files matched by `rag.sources` and the vault notes (to re-index changed ones); this project's `OPEN_ITEMS.md` and the work logs of the current and previous month | `.brainkit/rag.sqlite3` (changed files only) |
| `hook route` (UserPromptSubmit) | Claude Code | The prompt text (stdin), `orchestrator/ROUTING_TABLE.md`, the search index, whether `.claude/agents/dept-<dept>.md` or `~/.claude/agents/<dept>.md` exists | Nothing |
| `hook post` (PostToolUse) | Claude Code | The tool name and the written file path or shell command (stdin) | Marker files in `.brainkit/guard/` |
| `hook stop` (Stop) | Claude Code | The marker files | A block counter in `.brainkit/guard/` |
| `mcp` | Claude Code, from `.mcp.json` | The search index, `PATHS.md`, vault notes | The vault work log, only through the `log` tool |
| `init` | You | The package templates; the existing `.claude/settings.local.json`, `.mcp.json` and `.gitignore` | See below |
| Other commands | You | Project files and the vault; `cost` also reads `~/.claude/CLAUDE.md` to count its size | What the command describes: `map` writes `PATHS.md`, `vault sync` rewrites three tables in `00_SYSTEM/`, `log` appends to the work log, and so on |

`init` writes `brainkit.json`; the template files that do not exist yet; `bin/brainkit.py`; the
vault folders and files; `.claude/settings.local.json` (after copying the existing file to
`.claude/settings.local.json.bak-brainkit`); `.mcp.json`; four lines in `.gitignore`;
`.claude/agents/dept-*.md`; `PATHS.md`; and `.brainkit/`. It never overwrites an existing template
file, and it never writes `env`, `model` or permission settings.

## What is stored, and where

- `.brainkit/` holds derived data: the search index and the hook markers. It contains its own
  `.gitignore` (`*`), and `init` also adds it to the project's `.gitignore`.
- The search index stores the text of every indexed chunk in plain SQLite. Anything in an indexed
  file, including a secret pasted into a note, ends up in the index. The vault folders `98_PRIVATE/`
  and `99_INBOX/` are excluded by default (`rag.vault_exclude`). After removing a secret from a
  note, delete `.brainkit/rag.sqlite3` and run `index` again.
- A marker file keeps the path of a written file, or the first 150 characters of a shell command
  that matched `guard.work_commands`. The stop hook repeats that trace in its message to Claude.
  Markers older than 7 days are deleted the next time the `post` or `stop` hook runs.
- `secrets` and `deliver` report `path:line`, the kind of secret and the first 12 hex characters of
  its SHA-256 hash. They never print the value.

## Trust boundaries

- The hook commands run `bin/brainkit.py` from the project, which imports the `brainkit` package
  (from the project, or from the checkout the launcher points to). Anyone who can change those
  files can run code on your machine the next time Claude Code fires a hook. Review changes to them
  as you would review any script you execute.
- `init` writes hooks only to `.claude/settings.local.json`, which it git-ignores, so cloning a
  repository that uses brainkit does not turn its hooks on, unless that repository commits them in
  `.claude/settings.json`. Claude Code asks before it starts a project MCP server from `.mcp.json`.
- The stop hook can keep Claude working: it blocks the end of a session at most `guard.max_blocks`
  times (3 by default), then it only warns. Set `"guard": {"enabled": false}` in `brainkit.json` to
  turn it off.
- A failing hook exits with status 0, so it cannot break a session; the start and stop hooks show
  the error as a system message.

## Reporting a vulnerability

Please report security problems privately through GitHub's private vulnerability reporting for this
repository (the Security tab, "Report a vulnerability"), not in a public issue. Include the commit
you tested, your operating system and Python version, and the steps to reproduce the problem.
