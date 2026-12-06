# <department> AGENT.md

To add a department, copy this folder to `agents/<name>/`, then run
`python bin/brainkit.py agents sync`: the department becomes the Claude Code subagent
`.claude/agents/dept-<name>.md`. Add a row for it to the routing table (`orchestrator/ROUTING_TABLE.md`).

## Mission

One sentence: what this department does, for whom, and how it is measured.

## Can

- TBD

## Cannot

- Do outbound work without approval (STANDARDS.md section 5).
- Write to another department's `MEMORY.md`.

## Input and output

| | Location |
|---|---|
| Input | Entries in `journal/entries/` addressed to this department |
| Output | `outputs/<department>/YYYY-MM-DD_<topic>.md` |
| Record | `journal/entries/` (STANDARDS.md section 1) |

## KPI

- TBD: a measurable target
