# CANON_INDEX.md: where things are

A hand-maintained "what is where" index. The full generated list is `PATHS.md`; this file says
instead **which file answers which question**. Add a line here when you add a document or a script.
Broken references are reported by `python bin/brainkit.py check` (C9).

## Identity and contract

| File | Content |
|---|---|
| `CLAUDE.md` | Identity, boot order, token rule, working rules |
| `STANDARDS.md` | Journal schema, status, evidence, approval gates, authority ladder |
| `BRAIN_MANIFEST.md` | Generic files shared with sibling repositories |
| `brainkit.json` | Vault path, RAG sources, map and hook settings |

## Routing and departments

| File | Content |
|---|---|
| `orchestrator/ROUTING_TABLE.md` | Keyword to department table (read by the prompt hook) |
| `orchestrator/PRIORITIES.md` | Priorities for the current period |
| `agents/standard-agent/AGENT.md` | Template for a new department |

## Tools

| File | Content |
|---|---|
| `bin/brainkit.py` | Single entry point: map, index, search, vault, gates, hooks, MCP |
| `PATHS.md` | Generated path map. Not edited by hand |

## Where do I find...

| Question | Where |
|---|---|
| Where is this file | `PATHS.md` or MCP `paths` |
| Was this discussed before | MCP `search` or `python bin/brainkit.py search "..."` |
| Who or what is this client or project | MCP `vault_resolve`; in the vault, 00_SYSTEM/ROUTING_TABLE.md |
| What is left | OPEN_ITEMS.md in this project's vault folder |
| What did we do | LOG/ in this project's vault folder (one file per month) |
| Should I ask before doing this | `STANDARDS.md` section 5, approval gates |
| Can I call this done | `STANDARDS.md` section 4, evidence |
| How many tokens does a session cost | `python bin/brainkit.py cost` |
