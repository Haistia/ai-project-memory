# ai-project-memory

The command-line tool and Python package inside are called brainkit.

brainkit gives a repository a memory that Claude Code can use across sessions. Notes live in a
plain markdown vault that Obsidian can open. A local search index returns `path:line` ranges
instead of whole files. Claude Code hooks put a short status summary into every new session and
stop a session from ending before its work is logged.

The core is Python 3.10+ with the standard library only. There is nothing to install with pip.

## The problem

Claude Code starts each session without memory of the previous one. The usual workarounds either
cost tokens or get skipped:

- Putting everything into `CLAUDE.md` makes every session pay for every line, needed or not.
- Searching with Glob and Grep works, but each round puts file lists and whole files into the
  context.
- Written rules such as "log your work before you stop" are read and then skipped by the same agent
  that read them.

brainkit keeps the startup context small, gives the agent cheaper ways to find files and content,
and turns the logging rule into a hook.

| Problem | What brainkit does |
|---|---|
| Every session starts from zero; nobody knows what happened yesterday | The session-start hook adds the open-items counts, the urgent items and the latest work-log entries to the context |
| "Where is file X" takes several Glob/Grep rounds | `PATHS.md` lists every path in the repository with a one-line description; crowded folders are folded into one line |
| Files are read top to bottom to find one paragraph | Search results are `path:start-end`, so the agent reads only that range |
| Rules are written down but not followed ("log the work when done") | The stop hook blocks the end of a session that did work (a file write, a commit, a deploy) but wrote no work-log entry |
| Client and project names are looked up from scratch every time | An alias table in the vault and the MCP tool `vault_resolve` map a name to one note |
| Nobody knows what the setup costs in tokens | `brainkit cost` reports the fixed load per session and the search savings for a query |
| Department or role files are not Claude Code subagents | `agents sync` turns each `agents/<dept>/` folder into a `dept-<dept>` subagent |

brainkit was extracted from the author's own setup, in which several repositories share one vault.

## Requirements

- Python 3.10 or later
- Claude Code
- Obsidian, optionally: the vault is a plain folder of markdown files

## Install

Clone the repository anywhere, then run `init` from the root of the project you want to set up:

```bash
git clone https://github.com/Haistia/ai-project-memory.git ~/src/ai-project-memory
cd ~/work/myapp
python ~/src/ai-project-memory/bin/brainkit.py init --project myapp --vault ~/vault
python bin/brainkit.py doctor
```

Then open Claude Code in the project folder and approve the `brainkit` MCP server when Claude Code
asks. If you use Obsidian, open `~/vault` with "Open folder as vault".

What `init` does:

- Writes `brainkit.json` with every setting and its default value, and copies the project
  templates (`CLAUDE.md`, `STANDARDS.md`, `CANON_INDEX.md`, `BRAIN_MANIFEST.md`, `orchestrator/`,
  `agents/`, `journal/`, `knowledge/`, `outputs/`) where they do not exist yet. Existing files are
  never overwritten.
- Writes `bin/brainkit.py`, a small launcher that the hooks and the MCP server call. It imports the
  package from the checkout by absolute path. To make the project self-contained instead, copy the
  `brainkit/` folder into the project root before running `init`; the launcher then uses a relative
  path.
- Creates the vault if it does not exist and adds a numbered folder for this project (`01_MYAPP/`).
  Running `init --vault <same path>` in another repository gives it its own folder in the same vault.
- Merges four hook entries into `.claude/settings.local.json` (an existing file is first copied to
  `.claude/settings.local.json.bak-brainkit`) and adds the MCP server to `.mcp.json`. It writes no
  `env`, `model` or permission keys.
- Adds `.brainkit/`, `.claude/settings.local.json`, `.claude/*.bak-brainkit` and `.mcp.json` to
  `.gitignore`.
- Generates the department subagents, `PATHS.md` and the search index, and syncs the vault tables.

Running `init` again does not overwrite files you wrote. It keeps your values in `brainkit.json`, adds
what is missing, replaces brainkit's own hook and MCP entries (the settings backup is rewritten on
every run), and regenerates the derived files: `PATHS.md`, the generated subagents, the index and
the vault tables.

## Quick start

In the project folder, after `init`:

```bash
python bin/brainkit.py search "approval gates"             # results are path:line ranges
python bin/brainkit.py vault new client "Acme Widgets" --alias acme
python bin/brainkit.py vault sync                          # rebuild the registry and alias tables
python bin/brainkit.py vault resolve acme                  # -> client-001-acme_widgets
python bin/brainkit.py log --topic "setup" --done "installed brainkit" --evidence "doctor output"
python bin/brainkit.py cost --query "how does the stop hook block closing"
```

A search result looks like this:

```text
[1] STANDARDS.md:63-82 > STANDARDS.md: operating contract > 5. Approval gates  (score 6.1519)
    ## 5. Approval gates The order is always: finish the work, present it and STOP, apply it ...
```

Inside Claude Code the same functions are MCP tools (`search`, `paths`, `vault_resolve`, `log`), so
the agent can use them without a shell.

## How a session runs

1. **Start** (`hook start`): a few lines enter the context: a pointer to `PATHS.md`, the open-items
   counts, the urgent items and up to five work-log headings. The index refreshes itself for files
   that changed.
2. **Each prompt** (`hook route`): if the routing table matches, one line suggests a department; if
   at least two search terms match the same chunk, one line lists the three most relevant
   `path:line` ranges. Without a match nothing is printed.
3. **Work**: Claude finds files through `PATHS.md` or the MCP `paths` tool and content through MCP
   `search`, and reads only the returned line range. Names go through `vault_resolve`.
4. **Trace** (`hook post`): a file write inside the project, or a command such as `git commit`,
   `git push` or `deploy`, marks the session as having done work.
5. **Stop** (`hook stop`): if the session did work but wrote no work-log entry, the stop is blocked
   and Claude receives the `log` command to fill in. This happens at most 3 times per session;
   after that the hook only warns, so it cannot loop.

The context added at the start of a session in a fresh project (long lines shortened):

```text
[brainkit] myapp project brain.
- Read PATHS.md before searching for files (generated 0 days ago). Content search: MCP brainkit ...
- Open items board (01_MYAPP/OPEN_ITEMS.md): Urgent 0; On us 0; Waiting on others 0; Ideas / later 0
- Latest work-log entries (01_MYAPP/LOG):
  2026-12-06 21:05 | setup | session manual
- Rule: a session that did work adds a work-log entry with `python bin/brainkit.py log` before it ...
```

## How the hooks are wired into Claude Code

`init` merges these entries into `.claude/settings.local.json`. The interpreter path is the Python
that ran `init` (shown here as `/usr/bin/python3`):

```json
{
  "hooks": {
    "SessionStart": [
      {"hooks": [{"type": "command", "timeout": 30,
        "command": "\"/usr/bin/python3\" \"$CLAUDE_PROJECT_DIR/bin/brainkit.py\" hook start"}]}
    ],
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "timeout": 15,
        "command": "\"/usr/bin/python3\" \"$CLAUDE_PROJECT_DIR/bin/brainkit.py\" hook route"}]}
    ],
    "PostToolUse": [
      {"matcher": "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell|mcp__brainkit__log",
       "hooks": [{"type": "command", "timeout": 15,
        "command": "\"/usr/bin/python3\" \"$CLAUDE_PROJECT_DIR/bin/brainkit.py\" hook post"}]}
    ],
    "Stop": [
      {"hooks": [{"type": "command", "timeout": 20,
        "command": "\"/usr/bin/python3\" \"$CLAUDE_PROJECT_DIR/bin/brainkit.py\" hook stop"}]}
    ]
  }
}
```

| Event | Command | Output |
|---|---|---|
| SessionStart | `hook start` | JSON with `hookSpecificOutput.additionalContext` |
| UserPromptSubmit | `hook route` | Plain text lines, or nothing |
| PostToolUse | `hook post` | Nothing; writes marker files under `.brainkit/guard/` |
| Stop | `hook stop` | `{"decision": "block", "reason": "..."}`, or nothing |

The MCP server goes into `.mcp.json`:

```json
{
  "mcpServers": {
    "brainkit": {
      "command": "/usr/bin/python3",
      "args": ["/path/to/myapp/bin/brainkit.py", "mcp"],
      "env": {"BRAINKIT_ROOT": "/path/to/myapp"}
    }
  }
}
```

Both files hold absolute paths for one machine, which is why `init` uses the local settings file
and git-ignores `.mcp.json`. To share the hooks with a team, copy the entries into
`.claude/settings.json` and replace the interpreter path with one that exists on every machine
(for example `python3`). `init --no-hooks` and `init --no-mcp` skip either part.

A failing hook never breaks a session: errors exit with status 0, and the start and stop hooks show
the error as a system message.

## Commands

All commands run as `python bin/brainkit.py <command>`.

| Command | What it does |
|---|---|
| `init --project X --vault Y` | Set up a project (see Install) |
| `doctor` | Check the installation |
| `map` | Write `PATHS.md` |
| `index [--force] [--stats]` | Update the search index; unchanged files are skipped, deleted files are removed |
| `search "query" [--source S] [--top-k N] [--mode auto\|bm25\|vector] [--full] [--json]` | Search; results are `path:line` |
| `vault sync [--check] [--style]` | Rebuild the registry, alias and index tables in the vault; report broken links and alias clashes |
| `vault new <type> "<name>" [--alias A]` | Create a note: client, project, decision, dev, infra, communication, sop, research, kb |
| `vault resolve "<name>"` | Find the note for a name or alias |
| `log --topic T --done D [--out O] [--evidence E] [--open X]` | Add an entry to this month's work log, newest first |
| `agents sync [--check]` | Generate `.claude/agents/dept-<dept>.md` from `agents/<dept>/AGENT.md` |
| `check` | Structure checks: journal schema, status values, output names and locations, department files, broken links |
| `secrets [path ...]` | Scan for exposed keys; prints `path:line`, the kind and a sha256 prefix, never the value |
| `deliver <path> --forbidden "A,B"` | Delivery gate: forbidden names, unfilled placeholders, local paths, broken encoding, secrets |
| `cost [--query "q"]` | Fixed token load per session, and the search savings for a query |
| `brain status\|push <repo> [--apply]` | Copy the generic files listed in `BRAIN_MANIFEST.md` to a sibling repository (dry run by default) |
| `mcp` | stdio MCP server with the tools `search`, `paths`, `vault_resolve` and `log` |
| `hook start\|route\|post\|stop` | Hook entry points, called from the Claude Code settings |

`doctor`, `check`, `secrets`, `deliver`, `vault sync`, `agents sync --check` and `brain status`
exit with status 1 when they find a problem, so they can run in CI or a pre-commit hook.

## Search

The index is a SQLite file, `.brainkit/rag.sqlite3`. It covers the project's markdown files (`*.md`
at the root, `knowledge/`, `docs/`, `journal/entries/`, `outputs/`, `agents/`, `orchestrator/`) and
the vault, except `98_PRIVATE/` and `99_INBOX/`. It can be deleted at any time and rebuilt with
`index`.

- **Default: BM25, standard library only.** Text is split into chunks of about 350 tokens along
  headings and paragraphs, and every chunk keeps its line range. Words are folded (case, Turkish
  diacritics) and cut to their first five letters, so "payment" and "payments", or Turkish
  "kurulumu" and "kurulumda", become one term.
- **Optional: hybrid search with fastembed.** Run `pip install fastembed`, set `"embeddings": "auto"`
  in the `rag` section of `brainkit.json`, then run `index --force`. Results then combine the BM25
  and vector rankings with reciprocal rank fusion. `auto` uses
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`; with embeddings on, chunks shrink
  to fit the model's input window. fastembed downloads the model on first use.

The embedding path is tested only with a stub embedder (vector storage, rank fusion, re-index when
the model changes). It has not been tested against a real fastembed model in this repository.
Before relying on it, compare `search --mode vector` with `search --mode bm25` on your own notes.

Details: [docs/rag.md](docs/rag.md).

## Measuring

`cost` estimates 4 characters per token. These numbers come from a fresh `init` in an empty folder
(Windows 11, Python 3.12, 2026-12-06), not counting the user's own `~/.claude/CLAUDE.md`:

| Measure | Value |
|---|---|
| Fixed load per session: `CLAUDE.md`, `CANON_INDEX.md`, `orchestrator/PRIORITIES.md` and two subagent descriptions | about 1,290 tokens |
| `PATHS.md` for 29 files, read on demand | about 570 tokens |
| Search corpus: the templates plus the vault notes, 34 files | about 7,100 tokens |
| Top 5 chunks for "how does the stop hook block closing" | about 850 tokens; 88% of the corpus stays unread |
| `hook start`, median of 7 runs | 95 ms |
| `hook route`, median of 7 runs | 61 ms |

The corpus grows with your notes, while a top-5 answer stays bounded because chunks are split at
about 1.5 times `chunk_tokens`. To measure your own project, run
`python bin/brainkit.py cost --query "a typical question"`.

## Layout

```text
bin/brainkit.py          entry point (the hooks and the MCP server call it)
brainkit/                the package, standard library only
  __main__.py            command line
  config.py              brainkit.json and its defaults
  rag.py                 SQLite BM25, optional embeddings, hybrid ranking
  vault.py               vault: sync, new notes, work log, alias lookup, mirror
  hooks.py               SessionStart, UserPromptSubmit, PostToolUse, Stop
  pathmap.py             PATHS.md
  routing.py             routing table hints
  agents.py              department folders to Claude Code subagents
  gates.py               check, secrets, deliver
  cost.py                token report
  mcp_server.py          MCP server (stdio, JSON-RPC)
  brain.py               shared files across repositories
  setup.py               init and doctor
  textutil.py            folding, tokenizing, frontmatter, chunking
  templates/project/     files that init copies into a project
  templates/vault/       files that init copies into the vault
docs/                    design notes
tests/                   unit and end-to-end tests
```

## Documentation

| File | Topic |
|---|---|
| [docs/token-budget.md](docs/token-budget.md) | Where the tokens go, and the techniques behind brainkit |
| [docs/vault.md](docs/vault.md) | Vault layout, memory protocol, sync directions, work log and board |
| [docs/rag.md](docs/rag.md) | Index design, tokenizing, embeddings, MCP tools, settings |
| [docs/gates.md](docs/gates.md) | `check`, `secrets`, `deliver`, evidence, approval gates |
| [docs/agents.md](docs/agents.md) | Subagents, briefs, the department bridge, shared files across repositories |

The templates and all generated text are in English. The tokenizer and the parsers for the routing
table, the open-items board and the manifest also accept Turkish (folding, stopwords, section
names), because the tool was first used with Turkish notes.

## Limitations

- Default search is lexical (BM25) and does not find synonyms; turn on embeddings for that.
- Stemming keeps the first five letters of each word. Different words with the same first five
  letters collide.
- After Turkish characters are folded, the tokenizer keeps only ASCII letters and digits. Other
  accented letters split words, and text in non-Latin scripts (Cyrillic, Greek, Arabic, CJK)
  produces no search terms at all.
- The routing hint is keyword matching, not a decision.
- Token counts are estimates (4 characters per token): good for comparisons, not for billing.
- The hooks are tested with synthetic JSON payloads shaped like Claude Code's hook input, both by
  direct calls and through the command line. The test suite does not start Claude Code itself.
- The fastembed path is tested only with a stub embedder (see Search).
- Hook commands contain the absolute path of the Python that ran `init`. If that interpreter moves,
  run `init` again.
- `.mcp.json` holds absolute paths, so it is git-ignored; run `init` on each machine.
- `agents sync` drops `model:` lines from role files, so generated subagents run on the session model.
- CI runs on Linux and Windows; macOS is not tested.

## Removing brainkit from a project

Delete the four hook entries whose command contains `bin/brainkit.py` from
`.claude/settings.local.json`, remove the `brainkit` server from `.mcp.json`, and delete
`.brainkit/`, `bin/brainkit.py` and the generated `.claude/agents/dept-*.md` files. The templates
and the vault are plain markdown and stay readable without brainkit.

## Security

Hooks run local commands with your user's permissions. [SECURITY.md](SECURITY.md) lists what each
entry point reads and writes, and how to report a vulnerability.

## License

MIT, see [LICENSE](LICENSE).

Built and maintained by Batuhan Erdal (BatuEnchant, https://batuenchant.com).
