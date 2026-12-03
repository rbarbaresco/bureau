---
name: pr-review
use_when: Your own open PR in a registered repo (same repo, not a fork) has review comments to triage and apply. Someone else's PR: use peer-review. Not for new work from a ticket (use task or bugfix) or PRs from forks.
---
## triage
persona: staff-engineer
gate: approve

Read-only. Fetch the PR: `gh pr view <n> --json headRefName,isCrossRepository,reviews,comments,url` and the inline threads with `gh api repos/<owner>/<repo>/pulls/<n>/comments` (take owner and repo from the PR URL; this step runs outside the repo, so `{owner}` placeholders do not resolve). If `isCrossRepository` is true, stop: Bureau cannot push to a fork.
Write triage.md: the head branch, then one row per comment (id, author, `file:line`, quote) classified apply, disagree, needs a question or already resolved, each with a reason and the code it touches. For a reply, record the thread's root comment id (GitHub only accepts replies to a thread's first comment).
Stop here; the human approves the list (and may reclassify rows) before any code changes.
End the artifact with `## Open questions`: one numbered item per question, written `Short label: full question, with options and a default if there is a choice (Default: X)`. The label is what the Next block shows. Put statements and assumptions elsewhere in the artifact. Write "none" if there are no questions.

## fix
persona: staff-engineer
gate: approve
writes_code: true

Create the worktree on the PR's branch: `python3 scripts/worktree.py desk/<card-id> <repo> --branch <headRefName>`, then load the repo rules. Apply only the items the human approved in triage.md, test first where behaviour changes, one commit per logical fix.
Write fix.md: a table mapping each commit to the comment id it answers, test output, anything approved but not applied and why.
Commit all work before finishing; do not push.
End the artifact with `## Open questions`: one numbered item per question, written `Short label: full question, with options and a default if there is a choice (Default: X)`. The label is what the Next block shows. Put statements and assumptions elsewhere in the artifact. Write "none" if there are no questions.

## docs
persona: journalist
gate: none
writes_code: true

Load the repo rules. Read the code step's artifact and the branch diff (`git diff origin/<base>...HEAD`).
Find every README, doc and instruction file (`AGENTS.md`/`CLAUDE.md`) the change makes wrong or incomplete, and update it in the same branch, in the repo's own style. Commit before finishing; do not push (the `reply` step pushes).
If nothing is stale, edit nothing and write `Docs: none needed, <reason>`.
Write docs.md: each file updated and why, or the none-needed line. No gate: `reply` lists these commits for the human.
End the artifact with `## Open questions`: one numbered item per question, written `Short label: full question, with options and a default if there is a choice (Default: X)`. The label is what the Next block shows. Put statements and assumptions elsewhere in the artifact. Write "none" if there are no questions.

## review
persona: qa
gate: approve

As a read-only subagent, check the diff against the approved list in triage.md and fix.md: missed items, over-applied changes, a commit that answers the wrong comment. Check docs.md: does the diff leave any README, doc or instruction file stale? Rank a miss as a finding. Write review.md with findings ranked by severity.
Start review.md with `Highest severity: <high|medium|low|nit|none>` for this round: with `/setup-bureau` go-back on, `desk.py finish` reads it and may send the card back to the code step on its own.
Findings to fix: the human sends the card back to the code step ("Go back"); a clean review is approved as is. Feedback only redoes the review.

## reply
persona: staff-engineer
gate: approve
voice: operator

Draft the replies and show them to the human. Write reply.md (readable: which comment, what we say, the commit; then any docs commits from docs.md, which the push also carries) and reply.json:
`[{"in_reply_to": <review comment id or null>, "body": "..."}]`. A null id posts a PR comment. Replies to "disagree" and "needs a question" items say why, briefly; do not resolve threads (the reviewer does). `/approve` on this step runs `scripts/reply.py`, which pushes the card's commits to the PR's head branch (no force) and posts the replies. With no worktree (fix skipped) it skips the push and posts to the PR linked in card.md.
