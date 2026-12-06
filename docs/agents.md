# Subagents and departments

A subagent is useful and expensive. It knows only what its brief says, and the main session sees
only the summary it returns. Detail is lost in both handoffs, and neither side may notice. A
subagent's mistakes come back in the same confident tone as its findings.

## When to open one

| Open one | Do not |
|---|---|
| Two or more independent jobs (the same check on five sites) | Work that a few tool calls would finish |
| An answer needs many files read, and the dumps should stay out of the main context | A single read whose target you already know |
| A second opinion that does not depend on your own reading | Getting your own hypothesis confirmed |

Before opening several, say how many and roughly what they will cost. Do not do the delegated work
yourself at the same time; wait for the result.

## Brief template

The brief is the subagent's only context. Write it as you would for a colleague:

```text
Goal: <one sentence, measurable>
Already known or ruled out: <so it is not researched again>
Where to read: <file paths, PATHS.md, a suggested brainkit search>
Scope: <narrow and explicit; what not to touch>
Rules: no invented data, names or numbers; no outbound actions; "done" needs evidence; no secret values
Expected output: <format; if it writes a file, the path: outputs/<dept>/YYYY-MM-DD_...>
```

Skills do not pass your rules on to a subagent: write the rules into every brief.

On return: read every summary, check whether two subagents touched the same file, and verify
claims against the diff and the output.

## Model choice belongs in user settings

Generated subagents carry no `model:` line, so they run on the session model. If you want a rule
about which models subagents may use, put it in your user settings (`~/.claude/settings.json`), not
in project files. `init` writes no `env` or `model` keys into project or local settings, because
project settings take precedence over user settings and would override your choice.

## The department bridge

```bash
python bin/brainkit.py agents sync          # generate
python bin/brainkit.py agents sync --check  # exit 1 if generated files are out of date
```

| Source | Generated |
|---|---|
| `agents/<dept>/AGENT.md` | `.claude/agents/dept-<dept>.md`: a thin router that makes the subagent read `AGENT.md`, `RULES.md` and `MEMORY.md` |
| `agents/<role>.md` with a `name` in its frontmatter | `.claude/agents/<role>.md`, with any `model:` line removed |

- Generated files carry a marker comment and are not edited by hand. A file without the marker
  (written by hand) is never overwritten.
- A generated file whose source was deleted is removed.
- `standard-agent` (the template) and `orchestrator` (the main session itself) are skipped.
- The description of a generated subagent comes from the `description` field of `AGENT.md`, or
  from the first line under its `## Mission` heading.
- The router tells the subagent to use `PATHS.md` and `search` and read line ranges, to write
  output only under `outputs/<dept>/`, to record results in `journal/entries/`, to back claims
  with evidence and to get approval before outbound work.

Call it from Claude Code's Agent tool with `subagent_type: dept-<dept>`. When the routing table
matches a prompt, the prompt hook names the matching subagent in its one-line hint.

## Departments talk through the journal

Agents do not write to each other directly. The only channel is `journal/entries/`: a department
that finishes work leaves an entry with the target department and a tag (for example
`QA_NEEDED`). Each entry carries a `status`, and a non-terminal entry also carries `next_action`
and `owner`. "A new output file exists, so the work is done" is not a valid assumption; read the
status. `check` validates the entries (C1, C2).

## Shared files across repositories

When several repositories follow the same working rules, the rules live in one repository and are
copied to the others with `BRAIN_MANIFEST.md`, `brain status` and `brain push`.

```bash
python bin/brainkit.py brain status ../other-repo          # SAME / DRIFTED / MISSING per file
python bin/brainkit.py brain push ../other-repo            # dry run
python bin/brainkit.py brain push ../other-repo --apply
```

- A **managed** file is generic. It is not edited in a sibling repository; changes are made at the
  source and pushed.
- A file that is not listed in the manifest is never touched.
- **A managed file must not carry project-specific content.** A file that names one repository's
  departments or clients would be copied into unrelated repositories.
- Some files look generic but are not: a tag vocabulary usually differs per repository, and copying
  it blindly adds tags nobody uses.

**Derivation direction.** When `brain status` reports a file as DRIFTED, ask first: did this file
start here, or did it come from another repository? A file that matured in another repository and
was then generalized here must not be pushed back, because that would overwrite the richer
version. The Origin table in `BRAIN_MANIFEST.md` records such files, and `brain push` skips them for
their origin repository (status `NO_PUSH_BACK`). Copying them to other repositories is fine.

**One list.** The list of files to copy lives only in the manifest; the command reads it and keeps
no copy of its own. Two lists drift apart, and a file silently drops out of the check.
