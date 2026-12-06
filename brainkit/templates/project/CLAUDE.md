# {{PROJECT}}: project brain

This file is loaded into context in every session, so it stays short: every line here costs
tokens in every session. Details live in the files it points to.

## Boot order

1. This file.
2. The summary that the session-start hook adds to context (board counts, latest work-log
   entries). It is not read again.
3. `orchestrator/PRIORITIES.md`: what matters in this period.
4. Check the real state instead of trusting files blindly:
   `git log --oneline -10`, `git status --short`, `python bin/brainkit.py check`

Nothing else is read at boot. If a task concerns one department, read only that department's
`AGENT.md` and `MEMORY.md`, not all of them.

## Finding things (token rule)

- Looking for a **file**: `PATHS.md` or MCP `paths` first. Glob/Grep rounds are the last resort.
- Looking for **content**: MCP `search` or `python bin/brainkit.py search "question"`. Results are
  `path:line`; read only that range, not the whole file (Read with offset and limit).
- A **name** came up (client, project, decision): MCP `vault_resolve` or `00_SYSTEM/ROUTING_TABLE.md`
  in the vault. Do not scan the whole vault.
- Do not regenerate a large output; give its path under `outputs/`.

## Memory layers

| Layer | Location | Rule |
|---|---|---|
| Project record | `journal/entries/` | The only channel between departments. Past entries are never edited |
| Department | `agents/<dept>/MEMORY.md` | Only after a real observation, one dated line |
| Output | `outputs/<dept>/` | With a `YYYY-MM-DD_` prefix |
| Long-term context | Obsidian vault | Reasons, decisions, requests, lessons and the work log |
| Derived | `.brainkit/`, `PATHS.md` | Safe to delete, rebuilt by a command |

Never written anywhere: keys, passwords, tokens, personal data. Only "this file holds that kind of
credential".

## Working rules

- Routine, reversible work does not need approval; do it.
- Outbound work (push, PR, messages, publishing, payments, live systems): finish the work, present
  it and STOP, apply it after approval. If the approver cannot be reached, the default is "do not".
- Say "done" with evidence: the command that ran, the expected output, the actual output. Anything
  that cannot be verified is marked `TBD: who or where it comes from`, never made up.
- One primary skill per cycle.
- Open a subagent only for independent parallel work or for reading many files; the brief is narrow
  and self-contained.
- A session that did work adds a work-log entry to the vault before it closes
  (`python bin/brainkit.py log ...`). The stop hook enforces this.
- If two documents conflict, the authority ladder in `STANDARDS.md` applies.

## Commands

`python bin/brainkit.py` followed by: `map`, `index`, `search "..."`, `vault sync`, `vault new <type> "<name>"`,
`log ...`, `agents sync`, `check`, `secrets`, `deliver <path>`, `cost`, `doctor`.
