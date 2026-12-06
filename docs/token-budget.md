# Token budget

Principle: save tokens by reading less, not by switching to a weaker model. Second principle:
measure before optimizing. Each technique below says how it is measured.

There are two kinds of load:

| Load | When | Examples | Strategy |
|---|---|---|---|
| Fixed | Every session, whatever the task | `CLAUDE.md`, the subagent list, plugin skill lists, MCP tool names, the session-start hook output | Shrink it, measure it, remove what is not needed |
| On demand | When needed | File reads, searches, subagents | Go straight to the right place and read a range |

`python bin/brainkit.py cost` measures the first table; `cost --query "..."` measures the search
part of the second.

## 1. A short boot file that points to details

**What:** `CLAUDE.md` carries only identity, boot order, the token rule and the working rules.
Details (`STANDARDS.md`, department files, guides) are referenced and read when needed.

**Why:** `CLAUDE.md` loads in full in every session. A paragraph added there is paid for in every
session that does not need it.

**Also:** do not edit boot files often. Claude Code caches the start of the prompt; an edited boot
file changes that prefix, which then has to be cached again.

**Measure:** `cost` flags any boot file above 3,000 tokens as long.

## 2. Boot order: what is read and what is not

At start: `CLAUDE.md`, the hook summary, the priorities file and three state commands
(`git log --oneline -10`, `git status --short`, `check`). Explicitly not read:

- The whole journal: only the latest 3 entries. Older ones are found with search.
- All departments: only the `AGENT.md` and `MEMORY.md` of the department the task concerns.
- The whole vault: only the resolved entity's note and the notes it links to.

The state commands are there because files may not describe the current state of the world. If
the last entry is old, trust the command output, not the files.

## 3. Path maps: PATHS.md and CANON_INDEX.md

**What:** two indexes. `PATHS.md` is generated (`brainkit map`): every file with a one-line
description taken from its frontmatter, first heading or docstring. `CANON_INDEX.md` is kept by
hand and says which file answers which question.

**Why:** answering "where is X" with Glob and Grep puts each result list into the context, and it
often takes several rounds. The map answers in one read.

**Detail:** a folder with more than 25 files (journal, outputs) is folded into one line with the
file count, the extensions and the newest file, so the map does not grow with those folders. The
threshold is `map.fold_over`.

**Measure:** `map` prints the file count and the estimated tokens of `PATHS.md`.

## 4. Search: read a line range, not a file

**What:** each chunk carries its line range in the source file. A search returns
`knowledge/payments.md:32-43`; Claude reads that range (Read with offset and limit) or works from
the chunk text that the MCP `search` tool already returned.

**Why:** this is where most of the saving is. In a 400-line file the answer is often a dozen lines.

**Measure:** `cost --query "a typical question"` compares the tokens of the top 5 chunks with the
whole corpus. Details: [rag.md](rag.md).

## 5. Hooks that print nothing when nothing matches

**What:** the prompt hook (`hook route`) can print two hints: a department from the routing table
and the three most relevant paths from search. Without a match it prints nothing.

**Why:** a hook that runs on every prompt puts its output into the context on every prompt. A hook
that always says something is quietly expensive.

**Threshold:** the path hint appears only when at least two different query terms occur in the
same chunk (`rag.prompt_hint_min_terms`). A single-word coincidence produces no hint.

**Measure:** a hint line is a few dozen tokens; no match costs nothing.

## 6. The start hook prints a summary of the board, not the board

**What:** the start hook does not put the board (`OPEN_ITEMS.md`) into the context. It adds the
item count per section and the items of the Urgent section only. From the work log it adds the
heading lines of the latest 5 entries.

**Why:** the board and the log grow. Loaded in full, a 2,000-token board is paid for in every
session. Counts and urgent items are enough to decide where to start; the file is read when the
details are needed.

**Also:** the hook runs again after `/clear` and after compaction, so the state comes back when the
context is cleared.

## 7. Memory layers, and what is never written

| Layer | Location | Lifetime |
|---|---|---|
| Project record | `journal/entries/` | Permanent, append-only |
| Department | `agents/<dept>/MEMORY.md` | Permanent, written only after an observation |
| Long-term context | the vault | Permanent |
| Derived | `.brainkit/`, `PATHS.md` | Disposable, rebuilt by a command |

What stays out of memory is half of the saving: greetings, temporary debug output, terminal dumps,
abandoned ideas, facts that are already in the repository. Once written down they pollute the
search index and the start summary, and come back as noise in every later search.

Secret values (keys, passwords, tokens) and personal data go into no layer. Only a pointer is
written: "the key for service X is in file Y".

## 8. Names: resolve one note instead of scanning the vault

**What:** every vault note carries `aliases`, and `vault sync` builds an alias table from them. The
MCP tool `vault_resolve` maps a name used in conversation to one note. Lookups ignore case and
diacritics.

**Why:** without it, finding a name means reading many notes; a lookup in one table replaces that.
Rule: one alias points to one note, and `vault sync` reports a clash as an error.

## 9. Plugins and MCP servers only where they are needed

Every enabled plugin adds its skill list, agent list and MCP tool names to every session, whether
the session uses them or not. Install plugins with local scope in the projects that need them
rather than at user scope. `cost` does not see plugin skill lists or MCP tool names; compare the
output of `/context` in Claude Code before and after a change.

## 10. Hooks that inject text into every session

Some plugins add a long text to the context through a SessionStart hook on every start, after
`/clear` and after compaction. Besides the tokens, such a text can act as a second set of
instructions above your own ("always call skill X first"). If a plugin offers no way to turn off a
single hook, one option is a local copy of the plugin without its hooks, installed from a local
marketplace. Check what each plugin's hooks print before enabling it in every project.

## 11. A short skill list with the right candidates

Sort installed skills into three groups: a few **core** skills used every day, **occasional**
skills for a narrow situation, and **parked** skills that do not fit your work or conflict with
your rules. Decide by reading each skill file, not its one-line description, and write the reason
down.

A loaded skill brings its body into the context, and a long candidate list makes a wrong pick more
likely; the wrong skill then costs tokens and its instructions compete with yours. Rule: one
primary skill per cycle. A skill's claim to be "active in every response" ranks below that rule.

## 12. Use subagents sparingly

A subagent starts with its own context and reads the files it needs again. Use one only for
independent parallel work, or for reading many files when only the conclusion matters. Details:
[agents.md](agents.md).

- Do not delegate work that a few tool calls would finish.
- In read-heavy work, the subagent keeps the file dumps in its own context; only the result reaches
  the main context.
- Before opening several, say how many and roughly what they will cost.
- Do not do the delegated work yourself at the same time.

## 13. Do not regenerate large outputs

If a report or a table exists under `outputs/`, give its path instead of writing it again.

## 14. Enforce the rule with a tool, not with text

"Write to the vault when the work is done" was not followed while it existed only as text, and
later sessions researched the same things again. The stop hook made the rule mandatory, so each
session starts with the previous one's summary. As long as the agent that reads a rule is the agent
that breaks it, a written rule is not enough.

## Checklist

- [ ] Is the fixed total in `cost` reasonable, and is any boot file above 3,000 tokens?
- [ ] Is `PATHS.md` current (`map`)?
- [ ] Is the index current (`index --stats`)?
- [ ] Are plugins enabled only in the projects that need them?
- [ ] Does any hook print text on every prompt or start, and has its output been measured?
- [ ] Do the parked skills have a written reason?
- [ ] Is noise being written into the vault or the journal?
