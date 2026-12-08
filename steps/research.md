---
name: research
use_when: The answer is not in the code: library or API behaviour, options to compare, an approach nobody has tried. Before plan, or as the whole card when only an answer is wanted (then set `gate: approve`). Not when reading the repo answers it.
---
## research
persona: architect
gate: none

Find out. When the question touches a registered repo's code, load its rules first — a worktree if one exists, else `python3 hooks/rules.py desk/<card-id> <repo>` on the registered clone — and follow them, including a rule's pointer to a doc that governs the options compared. Read primary sources (official docs, the library's source, changelogs) and, where reading is not enough, try the options in the scratchpad: throwaway code, never the worktree. Write research.md: the question, findings with links or file:line, what was tried and what happened, one recommendation, and what is still unknown.
End the artifact with `## Open questions`: one numbered item per question, written `Short label: full question, with options and a default if there is a choice (Default: X)`. The label is what the Next block shows. Put statements and assumptions elsewhere in the artifact. Write "none" if there are no questions.
