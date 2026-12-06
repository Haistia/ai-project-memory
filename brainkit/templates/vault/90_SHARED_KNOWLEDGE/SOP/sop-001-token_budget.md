---
id: sop-001-token_budget
entity_type: sop
name: Token budget rules
scope: shared
aliases: [token rules, token budget, context budget]
updated: 
---

# Token budget rules

## Situation

Every line that enters the context costs money and attention. Fixed load (loaded in every
session) and on-demand load (read when needed) are managed separately. Do not optimize without
measuring: `python bin/brainkit.py cost`.

## Do

- Keep the boot file (`CLAUDE.md`) short; move details into the files it points to.
- Before searching for a file, read `PATHS.md`; for content use RAG; for names use the alias table.
- RAG results are `path:line`; read only that range.
- Read only the latest 3 journal entries, and only the files of the department involved.
- Enable plugins and MCP servers only in the projects that need them, with local scope.
- Hooks that inject text into every session stay short or go away; a hook with no match prints nothing.
- Do not regenerate a large output; give its path.
- Use subagents only for independent parallel work or for reading many files; read the returned
  summary, not a dump.

## Do not

- Read the whole vault or the whole journal.
- Load large files in every session "just in case".
- Follow a skill's claim to be "active in every response"; one primary skill per cycle.

## Evidence

The output of `python bin/brainkit.py cost --query "<typical question>"` shows how much of the
corpus stays unread when a question is answered.

## Related

[[MEMORY_PROTOCOL]], [[sop-002-subagent_use]]
