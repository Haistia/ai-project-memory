---
id: sop-002-subagent_use
entity_type: sop
name: Subagent use
scope: shared
aliases: [subagents, subagent rule]
updated: 
---

# Subagent use

## Situation

A subagent knows only what its brief says; the main session sees only the summary it returns.
Detail is lost in both handoffs. Several subagents running in parallel spend many tokens quickly.

## Do

- Open one only for two or more independent jobs, or when an answer needs many files read (the
  result comes back, the file dumps stay out of the main context).
- Brief: the goal, what was already ruled out, the files to read, a narrow scope, the expected
  output format. The rules (no invented data, no outbound actions, evidence required) are written
  into the brief.
- Before opening several subagents, say how many and roughly what they will cost.
- Read every returned summary. A subagent saying "done" is not evidence: check the diff and the output.
- Tie model choice to user settings, not to agent definitions; enforce it with settings, not text.

## Do not

- Delegate work that a few tool calls would finish.
- Do the delegated work yourself at the same time.
- Write the brief so that the subagent only confirms your hypothesis.

## Related

[[sop-001-token_budget]]
