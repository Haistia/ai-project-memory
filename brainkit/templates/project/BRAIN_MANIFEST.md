# BRAIN_MANIFEST.md: generic files shared with sibling repositories

When several projects use the same working rules, the rules live in one repository and are copied
to the others from here. If the list is kept in two places, the copies drift apart and a file
silently drops out of the check.

```
python bin/brainkit.py brain status ../other-project      # SAME / DRIFTED / MISSING
python bin/brainkit.py brain push ../other-project        # dry run
python bin/brainkit.py brain push ../other-project --apply
```

Rules:

- A MANAGED file is generic. It is not edited in a sibling repository; change it here, then push it.
- A MANAGED file carries no project-specific content: no client names, no department list, no
  industry data. Otherwise that content leaks into unrelated repositories.
- If a file matured in another repository and was generalized here, list it in the Origin table
  below. It is never pushed back to that repository: pushing back would overwrite the more complete
  version.

## MANAGED

- `STANDARDS.md`
- `agents/standard-agent/AGENT.md`
- `agents/standard-agent/RULES.md`
- `agents/standard-agent/MEMORY.md`
- `agents/standard-agent/HEARTBEAT.md`

## Origin (never pushed back)

| File | Repository it came from |
|---|---|
| `example/PATH.md` | example-repository-name |
