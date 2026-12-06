---
id: system-001-config
entity_type: system
name: Vault settings and rules
updated: 
---

# System Config

## Folders

| Folder | Content |
|---|---|
| `00_SYSTEM` | Protocol, settings, generated registry and alias tables |
| `NN_PROJECT` | One folder per project (repository): INDEX, OPEN_ITEMS, LOG and the entity folders |
| `90_SHARED_KNOWLEDGE` | Lessons that apply across projects: SOP, RESEARCH, KB |
| `98_PRIVATE` | Local only: kept out of Git by the vault `.gitignore` and never indexed. Ordinary notes never hold secret values |
| `99_INBOX` | Unsorted input; emptied once a week |

Several repositories can share one vault: each one gets its own `NN_` folder through
`brainkit init --vault <same path>`.

## Rules

- Id format: `<type>-<nnn>-<name>`, lowercase, underscores. File name = id + `.md`.
  Once created, an id does not change unless it must.
- Frontmatter: `id`, `entity_type`, `name`, `status`, `aliases`, `updated`.
- Dates are `YYYY-MM-DD`. No relative dates ("yesterday", "last week").
- Unverified information is marked in the frontmatter with `verification_status: required`.
- Information without evidence is not written; an empty section is better than an invented one
  ("No evidence yet.").
- Links use Obsidian wikilinks: `[[client-001-example]]`.

## Source of truth

- Current application state: the repository and the running system.
- Long-term context (reasons, decisions, requests, past attempts): this vault.
- On conflict, verify reality first, then update the vault.
