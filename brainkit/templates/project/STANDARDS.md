# STANDARDS.md: operating contract

Rules that a machine checks. Check: `python bin/brainkit.py check`.

## 1. Journal frontmatter

Every entry under `journal/entries/` starts with this header. File name: `YYYY-MM-DD_HHMM_<topic>.md`.

```yaml
---
id: 2026-01-15_1430_payment-bug     # file name stem, unique
created_at: 2026-01-15T14:30:00+00:00
source_agent: engineering           # department that wrote it
target_agent: qa                    # target department or null
tags: [QA_NEEDED]
status: pending                     # see section 2
owner: qa                           # required while the status is not terminal
next_action: regression test        # required while the status is not terminal
---
```

Past entries are never edited. A correction goes into a new entry.

## 2. Status model

| status | Meaning | Terminal |
|---|---|---|
| `pending` | work accepted, in progress | no |
| `needs_approval` | waiting for approval | no |
| `blocked` | blocked, `reason` required | no |
| `failed` | tried and failed, `reason` required | no |
| `passed` | verification passed, the flow continues | no |
| `completed` | done | yes |

"A new output file exists, so the work must be done" is not a valid assumption; read the status.

## 3. One primary skill per cycle

Each cycle runs one primary skill. A second skill runs in the same cycle only if the department's
`HEARTBEAT.md` lists that chain explicitly. A skill's own claim to be "active in every response" or
"always call X as well" ranks below this rule.

## 4. Evidence

A claim is closed with evidence. Work that changes a live system or leaves the machine carries a
`verification` block in its journal entry:

```yaml
verification:
  - cmd: python bin/brainkit.py deliver outputs/marketing/2026-01-15_proposal.md
    expect: "PASSED"
    actual: "PASSED"
```

- The command must be runnable. "Checked" is not evidence.
- `actual` is copied from the output, not typed by hand.
- If `expect` and `actual` differ, the status cannot be `completed`.
- Work that cannot be measured gets `verification: none` and a `reason`. That declares a gap; it
  does not hide one.
- Unknown values are not invented: `TBD: who or where it comes from`. Leaving the field empty and
  making a value up are both violations.

## 5. Approval gates

The order is always: finish the work, present it and STOP, apply it after approval.

| Area | Scope |
|---|---|
| Live systems | Site content, DNS, hosting, ads and budgets, sending email, social accounts |
| Infrastructure | Servers, stopping and starting services, cron, package installs, database schema |
| Accounts and money | Purchases, subscriptions, granting access to third parties, invoices |
| Git | push, PR, merge, tag, remote branches |
| Outbound messages | Email, chat, client portals, comments in issue trackers, file sharing |

Free to do: writing files, research, analysis, drafts, local branches and commits, read-only
commands, check scripts. Anything that stays on the machine and can be undone.

- If the approver cannot be reached, the default is **do not**.
- Approval is fresh: if the request changed, ask again.
- Irreversible work is a separate threshold; "it probably won't hurt" is not a reason.
- A proposal for a destructive operation includes the commands that undo it.

## 6. Secrets

A secret value is never written to the journal, an output, MEMORY, the vault or the RAG index.
Finding format: `file:line + kind + sha256(value)[:12]`. Scan: `python bin/brainkit.py secrets`.

## 7. Incident to invariant

An error that caused real harm (data loss, wrong delivery, lost access) is not closed with a
journal entry: add a dated line to `knowledge/INCIDENTS.md` together with the **invariant** it
produced. The invariant is built into the relevant file or a gate as a check. Lines are never deleted.

## 8. Authority ladder

If two documents conflict, the higher one wins:

| # | Layer |
|---|---|
| 1 | Correction log (`knowledge/ERRATA.md`) |
| 2 | Invariants from incidents (`knowledge/INCIDENTS.md`) |
| 3 | This contract |
| 4 | Standing rules for a specific client |
| 5 | `CLAUDE.md` and routing |
| 6 | Domain knowledge, department rules, skill bodies |

A loaded document overrides the model's training data. If the documents are silent, say so, then
fall back to general knowledge and mark it as such. A conflict is reported, not resolved silently.
