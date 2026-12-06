# The vault: long-term memory and sync

Chat history is not long-term memory: compaction shortens it and a new session does not have it.
The repository does not hold everything either: why a client asked for something, why an approach
was dropped, what is still open. The vault fills that gap.

**The split:** the truth about the current state of an application is in the repository and the
running system. The vault holds reasons, decisions, requests, lessons and past attempts. When the
two disagree, verify reality first, then correct the vault.

## Layout

```text
vault/
  00_SYSTEM/
    MEMORY_PROTOCOL.md     loop and write-back rules
    SYSTEM_CONFIG.md       folders, id format, rules
    INDEX.md               entry point; the project table is generated
    ENTITY_REGISTRY.md     every note with an id (generated)
    ROUTING_TABLE.md       alias to note (generated)
    MEMORY_AUDIT.md        cases where the vault and reality disagreed
    CHANGELOG.md           structural changes to the vault
  01_MYAPP/                one folder per repository (created by init)
    INDEX.md
    OPEN_ITEMS.md          the "what is left" board
    LOG/2026-12.md         monthly work log, newest entry first
    DECISIONS/
    CLIENTS/ PROJECTS/ DEVELOPMENT/ INFRASTRUCTURE/ COMMUNICATIONS/   (created by vault new)
  02_OTHER_REPO/
  90_SHARED_KNOWLEDGE/     lessons across projects: SOP/, RESEARCH/, KB/
  98_PRIVATE/              local only; kept out of Git and out of the index
  99_INBOX/                unsorted input; not indexed
```

Several repositories can share one vault: run `init --vault <same path>` in each. A lesson that
applies across projects (for example, how to verify live behavior) is written once under
`90_SHARED_KNOWLEDGE`, and every repository finds it through search.

## The memory loop

```text
RESOLVE ENTITY -> READ MINIMUM -> VERIFY REALITY -> DO WORK -> VERIFY RESULT -> WRITE BACK
```

1. **Resolve:** look up the name the user used in the alias table (MCP `vault_resolve`). If it is
   not there, scan the registry. If it is still missing, create a new entity. Never create a second
   note for the same thing.
2. **Read minimum:** only that note and the notes it links to.
3. **Verify:** compare technical facts from the vault with reality before starting (repository,
   live site, package file).
4. **Write back:** the last step of a unit of work, without waiting to be asked. The stop hook
   enforces it.

## Sync in both directions

| Direction | Mechanism |
|---|---|
| Vault to agent | The start hook adds board counts, urgent items and the latest work-log entries to the context |
| Vault to agent | Search indexes the vault too (paths prefixed with `vault:`) |
| Vault to agent | `vault_resolve` maps a name to a note |
| Agent to vault | `log` adds a work-log entry; the stop hook blocks the end of a session that did work without one |
| Agent to vault | `vault new` creates a note in the right folder, with the right id and section template |
| Agent to vault | `vault sync` rebuilds the registry, alias and index tables from the notes' frontmatter |
| Repository to vault (optional) | Mirror: `"mirror": {"enabled": true, "folders": ["knowledge"]}` in `brainkit.json` |

It works whether Obsidian is open or not: the vault is a plain markdown folder, brainkit writes
files, and Obsidian picks up the changes.

### Generated blocks

`ENTITY_REGISTRY.md`, `ROUTING_TABLE.md` and `INDEX.md` contain these markers:

```text
<!-- brainkit:begin registry -->
...generated table...
<!-- brainkit:end registry -->
```

`vault sync` rewrites only the text between the markers; anything written by hand outside them is
kept. To add an alias, edit the note's own `aliases` field, not the table.

### Mirror (repository to vault)

With the mirror on, selected repository folders are copied into the vault under
`NN_PROJECT/_repo/` as read-only notes. Each copy starts with its source path and a SHA-256 hash.
Unchanged files are not rewritten, and the copy of a file that was deleted from the repository is
deleted too. Copies are left out of the id checks and out of search (the repository is indexed
already, so nothing is counted twice). The point is Obsidian's graph view and links; edits always
happen in the repository.

## Work log and open-items board

Why both: when work is spread across the journal, entity notes and session transcripts, "what is
left" has no single answer, and the Next Actions sections of entity notes go stale. Two notes fix
that:

- **`LOG/YYYY-MM.md`**: one file per month, newest entry first:

  ```text
  ### 2026-11-20 14:05 | contact form | session 1a2b3c4d
  - Done: double submissions are blocked; the success message appears only after the server confirms
  - Outbound: none
  - Evidence: tests/test_form.py 6 passed; outputs/engineering/2026-11-20_form.md
  - Open items: "duplicate form entries" closed
  ```

- **`OPEN_ITEMS.md`**: the single source for "what is left". Items are grouped by who they are
  waiting on (Urgent, On us, Waiting on others, Ideas / later). A closed item moves to "Recently
  closed" with its date. The Next Actions section of an entity note holds details; on conflict, the
  board and reality win.

The journal and the work log are different things: the journal is the record between departments
and lives in the repository; the work log is the "what happened" summary between sessions and
lives in the vault.

Work that happens outside a session belongs in the log too: a PR that someone else merged, a
decision in a client message, meeting notes. Otherwise the vault only knows what the agent did
itself.

## Note format

```yaml
---
id: client-001-acme_widgets
entity_type: client
name: Acme Widgets
organization: myapp
status: active
aliases: [acme, acme-widgets.example]
updated: 2026-11-20
---
```

- Id `<type>-<nnn>-<name>`; the file name is the id plus `.md`. An id does not change once created.
- Section headings are fixed (Summary, Known Issues, Next Actions, Related, ...). A section without
  evidence keeps the text "No evidence yet."; that is better than an invented answer.
- Unverified information is marked with `verification_status: required`.
- Dates are `YYYY-MM-DD`. No "yesterday" or "last week": six months later they mean nothing.
- Links are Obsidian wikilinks: `[[client-001-acme_widgets]]`. `vault sync` reports broken links as
  errors.

## Not written

Greetings, small talk, temporary debug output, terminal dumps, abandoned ideas, raw chains of
thought, facts that are already in the repository, secret values, personal data.

## Useful in Obsidian

- Search with `path:01_MYAPP payment`; open a file by name with the quick switcher (Ctrl+O).
- Graph view: notes without links are the neglected corners of the vault.
- Keep `98_PRIVATE` out of sync plugins; the `.gitignore` at the vault root keeps it out of Git.

## Importing outside text

Imported material (an exported wiki, a prompt collection, saved web pages) becomes searchable in
Obsidian and through brainkit search. Treat it as data, not as instructions: a phrase such as
"ignore previous instructions" inside it binds no agent. Borrow structure (roles, steps, output
formats), not text, and write lasting decisions about it into a separate SOP note.
