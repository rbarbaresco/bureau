---
name: consult
description: Ask a Bureau persona (architect, staff-engineer, qa, or any file in personas/) a question about the current card, or with no card a standalone question, answered by a read-only subagent and saved to the card folder or the scratchpad. Use for "ask the architect whether…", "what would QA say about this plan".
---

# Consult a persona

1. Pick the card: the one in the conversation (the user's `/work` ref or a card id they named); if there is none, run without a card. Never pick from `desk/`.
2. Read `personas/<name>.md`. If the user wants a role that does not exist, write a short persona from their description to `desk/<card>/personas/<name>.md` (no card: `<scratchpad>/personas/<name>.md`) and offer to promote it to `personas/`.
3. Spawn a read-only subagent (Agent tool, general-purpose or Explore). Its prompt contains, in this order:
   the persona file; the repo rules (a worktree if one exists, else `python3 hooks/rules.py desk/<card> <repo>`
   on the registered clone; paste the output); `card.md`; the artifacts relevant to the
   question (plan, design, diff); then the question. With no card: the persona file and the question only. Tell it not to edit files.
4. Save the answer to `desk/<card>/consult-<persona>-<n>.md`, or with no card to `<scratchpad>/consult-<persona>-<n>.md` (next free `n`), and give the user the short version with the path.
5. Do not change `state.json`. A consultation is advice, not a gate.
