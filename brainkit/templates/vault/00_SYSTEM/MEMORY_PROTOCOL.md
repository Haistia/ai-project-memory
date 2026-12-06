---
id: system-002-memory_protocol
entity_type: system
name: Memory protocol
updated: 
---

# Memory Protocol

This vault is the long-term memory between sessions. Chat history is not long-term memory. The
truth about the current state of an application is always in the repository and the running
system; what lives here is reasons, decisions, requests, lessons and past attempts.

## Loop

```text
RESOLVE ENTITY -> READ MINIMUM -> VERIFY REALITY -> DO WORK -> VERIFY RESULT -> WRITE BACK
```

## Resolve

1. Look up the name the user used in [[ROUTING_TABLE]] (or with MCP `vault_resolve`).
2. If it is not there, scan [[ENTITY_REGISTRY]].
3. If it is still missing, create a new entity: `python bin/brainkit.py vault new <type> "<name>" --alias ...`

Do not create a second entity for the same thing. When unsure, stop and ask.

## Read

Read only the relevant entity notes. Do not scan the whole vault. A typical chain:

```text
client-001 -> project-002 / dev-003 / infra-001 -> related decision notes
```

## Verify

Technical facts in the vault are compared with reality before work starts: the repository, the
running site, the server, the package file. If they disagree, verify reality first, then correct
the vault and, if it matters, add a line to [[MEMORY_AUDIT]].

## Write back

Not optional, and it does not wait for the user to ask. It is the last step of a meaningful unit
of work.

Meaningful: a code or site change, a push or PR, a bug found, a client request or decision, an
access change, a measurement. Not meaningful: temporary debug output, a one-off read, small talk.

1. One entry in the work log `LOG/YYYY-MM.md` in the project folder (newest first):

   ```text
   ### YYYY-MM-DD HH:MM | <topic> | session <first 8 characters>
   - Done: one or two sentences, what changed
   - Outbound: none | PR, push, message; who approved it
   - Evidence: file paths, command output, PR
   - Open items: added / closed / unchanged
   ```

   As a command: `python bin/brainkit.py log --topic ... --done ... --evidence ...`
   The stop hook blocks the end of a session that did work but wrote no entry.
2. If an open item was added or closed, update the `OPEN_ITEMS.md` board in the project folder.
3. In the affected entity note, update only the section that changed:

| Information | Where it goes |
|---|---|
| Code, packages, deploys | dev entity |
| Server, DNS, hosting | infra entity |
| Client request, preference, constraint | client entity |
| Long-term decision | decision note |
| Lesson that applies elsewhere too | sop or research note under `90_SHARED_KNOWLEDGE` |
| Unsolved problem | Known Issues in the related entity |
| Next step | `OPEN_ITEMS.md` (details in the entity's Next Actions section) |

Do not rewrite whole files, and do not touch unrelated notes.

## Not written

Greetings, small talk, temporary debug output, terminal dumps, abandoned ideas, raw chains of
thought, information that is already in the repository, secret keys, passwords, tokens, personal data.

## Generated files

The `brainkit:begin` blocks in [[ENTITY_REGISTRY]], [[ROUTING_TABLE]] and [[INDEX]] are generated
by `python bin/brainkit.py vault sync`; do not edit them by hand. Text outside the blocks is kept.
To add an alias, edit the note's own `aliases` field, then run sync.
