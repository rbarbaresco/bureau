# Bureau

A desk for running work items (tickets, issues, stories) through named, gated workflows.
Start with `/work`. State lives in `desk/<card-id>/`; reusable parts live in `workflows/`, `steps/` (a catalogue of steps to build workflows from) and `personas/`.

## Rules for every step

- **Read the target repo's rules before reading or touching its code.** Run
  `python3 hooks/rules.py desk/<card-id>/worktrees/<repo>`, or, before a worktree exists,
  `python3 hooks/rules.py desk/<card-id> <repo>` (rules from the registered clone), and follow what it
  prints (repo instruction files, their parent folders' files, and these base rules), including a rule's
  pointer to a doc that governs the area. The gate hook denies code edits until the worktree's rules are
  loaded; it also denies them after any of those files change.
- **Never edit the Bureau checkout itself.** A session that will change code starts with `/work` and works
  only in that card's worktree (`desk/<card-id>/worktrees/<repo>`). Two sessions in the root share one working tree.
  The gate hook does not enforce this outside worktrees; it is on you.
- **Never approve your own gate.** Only the human's `/approve` records approval. Do not write
  `approvals.json`. After a gated step finishes, set `awaiting` in `state.json` to that step's id and stop.
  The one standing approval is `bureau.json`, written only by the human's `/setup-bureau`: a card copies it at start,
  and it can drop the code step's gate (`auto_advance`), let `desk.py finish` send a review back to the code step
  (`go_back`), or let `scripts/backlog.py hit` comment on a known Bureau issue (`issue_comments`). Do not write `bureau.json` either.
- **One writer per unit of work.** Read-only roles (review, QA, triage) run as subagents; give
  them the rule output in their prompt.
- **State files:** `state.json` (progress, you may update `current` and `awaiting`),
  `approvals.json` (human only), `ack.json` (written by `rules.py`), `card.md`, and one artifact per step.
- **Never rename a card folder;** the claim log, branch and worktree are bound to its name. After moving the Bureau
  folder, fix `repos.yaml` and run `python3 scripts/desk.py doctor`.
- **Writes to a tracker** (comments, creating issues, status changes) need the human's
  explicit approval first. `/approve` on the `pr` step is the approval to open the PR, as a draft. Merging is the human's.
- Say where the work landed at the end of each reply: path, branch, commit state, files.
