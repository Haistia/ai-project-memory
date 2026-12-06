# Gates, evidence and approval

Rules that live only in markdown depend on the model remembering them. The gates are their
measurable form, and they all work the same way: **they measure and report; they never fix
anything silently.** Exit status 0 means clean and 1 means a finding, so they can run in CI or
from a hook.

## check: the structure contract

```bash
python bin/brainkit.py check
```

| Code | What it checks |
|---|---|
| C1 | A journal entry has frontmatter with `id`, `created_at`, `source_agent` and `status`, and its `id` matches the file name |
| C2 | `status` is valid; a non-terminal entry has `next_action` and `owner`; a `blocked` or `failed` entry has a `reason` |
| C4 | Every `.md` and `.html` file under `outputs/` starts with `YYYY-MM-DD_` |
| C5 | No department writes inside its own folder (`agents/<dept>/outputs/`) |
| C6 | Each department has `AGENT.md`, `RULES.md`, `MEMORY.md` and `HEARTBEAT.md` |
| C8 | Each department appears in the routing table |
| C9 | Relative markdown links, and the paths referenced in `CANON_INDEX.md`, exist |

The codes C3 and C7 are not used. C9 matters because `CANON_INDEX.md` exists to make lookups
cheap; a broken path in it sends the agent back to searching.

## secrets: exposed keys

```bash
python bin/brainkit.py secrets            # the whole repository
python bin/brainkit.py secrets outputs/   # one folder
```

Output format: `path:line  kind  sha256:<first 12 hex characters>`. **The value is never printed**,
neither on screen nor into a file. Known and accepted findings (for example an old key that is
scheduled for rotation) go into `.brainkit/secret-baseline.txt` as their SHA-256 prefix, one per
line. That records a debt; it does not forgive it.

Recognized kinds: Anthropic, OpenAI, AWS access key, GitHub token, Slack token, Google API key,
Stripe live key, private key blocks, JWT, Telegram bot token, and assignments such as
`password = "..."` (values that look like placeholders are skipped).

## deliver: the delivery gate

```bash
python bin/brainkit.py deliver outputs/marketing/2026-11-20_proposal.md --forbidden "Other Client,Another Brand"
```

| Code | What it catches |
|---|---|
| D1 | A forbidden name, for example another client or brand. Case and diacritics are ignored |
| D2 | An unfilled template: `{{...}}`, `TODO`, `TBD`, lorem ipsum, `[CLIENT NAME]` |
| D3 | A local file path: an absolute path into a Windows or Unix user folder |
| D4 | Broken character encoding (mojibake) |
| D5 | A secret value |
| D6 | An em or en dash (only with `"deliver": {"forbid_dashes": true}` in `brainkit.json`) |

D1 is the most serious: a document for one client that names another client is a trust problem
and can be a legal one. A fixed list of forbidden names can live in `brainkit.json` under
`deliver.forbidden`. The last line of the output is `PASSED` or `BLOCKED`.

## Evidence

A claim is closed with evidence; "checked" is not evidence. A journal entry for work that changed
a live system or left the machine carries:

```yaml
verification:
  - cmd: python bin/brainkit.py deliver outputs/marketing/2026-11-20_proposal.md
    expect: "PASSED"
    actual: "PASSED"
```

- `actual` is copied from the output, never typed by hand.
- If `expect` and `actual` differ, the work cannot be `completed`.
- Work that cannot be measured carries `verification: none` and a `reason`. The gap is declared,
  not hidden.
- Unknown values are not invented: `TBD: who or where it comes from`.
- A subagent's "done" is not evidence; check the diff and the output.

`check` does not parse the `verification` block. It is a convention written into `STANDARDS.md`,
which the generated subagents read.

## Approval gates

The order is always: **finish the work, present it and STOP, apply it after approval.**

| Area | Scope |
|---|---|
| Live systems | Site content, DNS, hosting, ads and budgets, sending email, social accounts |
| Infrastructure | Servers, services, cron, package installs, database schema |
| Accounts and money | Purchases, subscriptions, granting access to third parties |
| Git | push, PR, merge, tag |
| Outbound messages | Email, chat, client portals, comments in issue trackers, file sharing |

Free to do: anything that stays on the machine and can be undone (writing files, research, drafts,
local commits, check scripts).

- If the approver cannot be reached, the default is **do not**.
- Approval is fresh: if the request changed, ask again.
- Irreversible work is a separate threshold; "it probably won't hurt" is not a reason.
- A proposal for a destructive operation includes the commands that undo it.

These are written rules in `STANDARDS.md`. brainkit does not enforce them with a hook; use Claude
Code's permission settings for that.

## Authority ladder

If two documents conflict, the higher one wins: the correction log (`knowledge/ERRATA.md`), then
invariants from incidents (`knowledge/INCIDENTS.md`), then the operating contract (`STANDARDS.md`),
then standing rules for a specific client, then `CLAUDE.md` and routing, then domain knowledge,
department rules and skill bodies.

- A higher layer overrides a lower one without deleting it; the correction lives in the overlay.
- A conflict is reported, not resolved silently.

## Incident to invariant

An error that caused real harm is not closed with a journal entry. It gets a dated line in
`knowledge/INCIDENTS.md` together with the invariant it produced, and the invariant is built into a
file or a gate as a check. Example: a large merge pulled a virtual environment folder into a
repository and multiplied its size. Invariant: before applying a large merge, measure the number
and the total size of the new files.
