---
name: plan
use_when: The approach, blast radius or test strategy is not obvious from the card. Not for changes whose approach is obvious (understand covers them) or defects (fold the plan into reproduce or the bugfix plan).
---
## plan
persona: architect
gate: approve

Load the repo's rules before reading its code — a worktree if one exists, else `python3 hooks/rules.py desk/<card-id> <repo>` on the registered clone — and follow a loaded rule's pointer to a doc that governs the planned area. Cite the rule or doc you rely on when the plan picks between options.
Write plan.md: approach, files and callers affected, test strategy, risks, and what is deliberately out of scope.
Stop here; the human approves before any code. Set `loop: true` only if every version of the plan is something the human signs off in turn; plain feedback already redoes the step.
End the artifact with `## Open questions`: one numbered item per question, written `Short label: full question, with options and a default if there is a choice (Default: X)`. The label is what the Next block shows. Put statements and assumptions elsewhere in the artifact. Write "none" if there are no questions.
