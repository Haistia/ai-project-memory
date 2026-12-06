---
id: decision-001-{{SLUG}}_memory_layout
entity_type: decision
name: {{PROJECT}} brainkit memory layout
organization: {{PROJECT}}
status: active
aliases: [{{PROJECT}} memory layout]
updated: {{TODAY}}
---

# {{PROJECT}} brainkit memory layout

## Context

Claude Code does not see past sessions. Loading everything into context burns tokens; loading
nothing means the same questions are researched again in every session.

## Decision

On {{TODAY}} the `{{PROJECT}}` repository was set up with brainkit:

- Long-term context lives in this vault; the current truth lives in the repository.
- At session start only the short boot file and the hook's summary are loaded.
- File lookup through `PATHS.md`, content search through RAG (`path:line` results), names through
  the alias table.
- A session that did work cannot close without a work-log entry (stop hook).

## Alternatives

- Putting everything into `CLAUDE.md`: all of it loads in every session and costs more as it grows.
- Relying on chat history only: it is lost on compaction and in a new session.

## Consequences

- Writing to the vault became a step of the work; if it is skipped, the hook reminds.
- Generated tables (`vault sync`) are not edited by hand.

## Related

[[MEMORY_PROTOCOL]], [[sop-001-token_budget]]
