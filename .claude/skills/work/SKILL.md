---
name: work
description: Start or resume a work item (ticket, issue, Sentry link, pasted story, or an existing card ID) in Bureau. Reads the card, shows an overview, proposes a workflow, then runs it step by step with human gates. Use for "let's work on this task" and /work.
---

# /work <ref> [workflow]

`<ref>` is a card ID already in `desk/`, a GitHub issue/PR URL or `owner/repo#n` (or `<repo> <n>`: card `<repo>-<n>`, never a workflow named `<n>`), a Jira key or URL, a Sentry link, or pasted text.
Paths below are relative to the Bureau root. Never run steps the human did not confirm.
When the shell may be in a card worktree (after a code step), run `desk.py`, `pr.py`, `reply.py`, `post_review.py` and `archive.py` as `cd <Bureau root> && python3 scripts/… desk/<card>`, with the root's absolute path: the gate follows that one leading `cd` for those five only.

## 1. Resume or intake

- A hook claims the card for this session when you type `/work <id>`. If it printed "Took over …" above, tell the user that line (past sessions); if it blocked, the card is held by a live session: stop.
- Run `python3 scripts/desk.py list`. If `<ref>` matches a run: read its `state.json`, `card.md`, latest artifact; go to **Run loop** (resume rules there).
- A `desk/<card-id>/` folder with `card.md` but no `state.json` means intake is done and no workflow was confirmed yet: go to step 3.
- Otherwise fetch the card and write `desk/<card-id>/card.md` with the Write tool (a hook claims the card on that write) (title, source link, description, acceptance criteria if any, comments that matter):
  - GitHub: `gh issue view <ref> --json title,body,labels,url,comments`. Card id: `<repo>-<number>`.
  - GitHub PR (`<repo> pr <n>`, a `/pull/<n>` URL, or `owner/repo#n` that `gh pr view` resolves): `gh pr view <ref> --json title,body,url,author,headRefName,isCrossRepository,reviews,comments`. Card id `<repo>-<n>`; if that id exists in `desk/` or `desk/.archive/`, use `pr-review-<repo>-<n>`. Compare `author.login` with `gh api user -q .login` and record both in `card.md`. Yours and `isCrossRepository` false: propose `pr-review` in §3. Anything else (someone else's PR, or any fork, since Bureau cannot push to one): propose `peer-review`, which never commits or pushes. To change a teammate's same-repo branch anyway, the user names `pr-review`.
  - Jira: `acli jira workitem view <KEY> --json`. Card id: the key.
  - Sentry (no CLI installed): use a Sentry tool if one is connected; otherwise ask the user to paste the issue.
  - Pasted text: save as given. Use the id the user gave, else make a short kebab-case slug from the title (the user can rename it); do not ask. `done` is reserved (`/approve done`), never a card id.
  - Fetch failed or tool missing: say so and ask for pasted text, ending with a Next block ("paste the ticket text"). Do not guess content.

## 2. Overview (for the human to read)

Before reading a registered repo's code, load its rules — a worktree if one exists, else
`python3 hooks/rules.py desk/<card-id> <repo>` on the registered clone — and follow them; say in the
overview when a rule bears on what is asked.

Before sizing, check the card against the repo as it is now: read the code it points at, `git log` for the area,
and open or linked PRs/issues. Also run `python3 scripts/backlog.py` (Bureau's own open issues, short versions only).

A repo the card needs that `repos.yaml` does not list may already be cloned beside the registered ones: check the parent
folders of the paths already listed there. If exactly one `<parent>/<name>` is a git work tree (`git -C <dir> rev-parse
--is-inside-work-tree`), append it to `repos.yaml` under `repos:` — a `<name>:` entry with just its `path:`, no `test:`
(`base` keeps its default) — and say so in the overview, or in the reply when the need only appears later in the run loop.
With none or several matches, or no `repos.yaml`, ask the human, as before: never guess a path.

Then, at most ten lines: **Context** (one plain sentence from `card.md` saying what the
card is about and why it was raised, for a reader who hasn't seen the card); **Validity** (`valid`, `real bug`,
`already fixed`, `stale or partly wrong` (claims don't match the code), `duplicate`, `nitpick` or `unverifiable`, with
a one-line reason and a file or PR reference); what is asked; acceptance criteria and what is unclear; the likely
repo(s) from `repos.yaml`; size and risk (auth, data, infra, migrations); **Bureau backlog** (for a Bureau card, planned
changes that overlap it; for any card, known Bureau limits or planned fixes that bear on the task, by `#N`; or `none`).
Flag anything blocking.

If Validity is not `valid` or `real bug`, say so right after Context and stop: the human decides to continue, close the
card, or fix the card text. Still show the rest of the overview, but do not propose a workflow until they answer. On
"continue" go to §3; after a card-text fix, redo §2. A card with no repo pointers is `unverifiable`.

## 3. Workflow

- `python3 scripts/workflow.py list` prints each workflow's "use when". Pick the best match and give the reason in one line,
  or say none fits and propose a custom step list (same format as `workflows/*.md`: `## step-id`, `persona:`, `gate:`, `writes_code:`, `loop:` (gated steps that repeat), `voice: operator` (steps that draft text for other people), instructions;
  write it to `desk/<card-id>/workflow.md`). If the user named a workflow, use it.
- Build a custom list from the step catalogue: `python3 scripts/workflow.py steps` prints each step's "use when"; read the
  `steps/<id>.md` files you pick and adapt their text to the card. When a workflow fits but misses a step (a `reproduce`, a
  `migration`), offer that catalogue step as an addition. Any gated step can set `loop: true` when each round needs its own
  approval and only the human ends it (a `publish` step is the example); it is not tied to one step.
- Show the steps by pasting the table `python3 scripts/workflow.py show <name|file>` prints, unchanged (step, persona, voice, gate, writes code).
  If the repo's rules require an entry that needs the PR number (a changelog fragment), propose a `followup` step after `pr` (`steps/followup.md`).
  The human accepts or edits (add, skip, reorder, change a gate, persona or voice). **Wait for confirmation.**
- On confirmation: `python3 scripts/workflow.py start <name|desk/<card-id>/workflow.md> desk/<card-id>`.

## 4. Run loop

For the current step in `state.json`:

1. Read the step's section in `desk/<card-id>/workflow.md` and its persona in `personas/<persona>.md` (or `desk/<card-id>/personas/`).
   A step with `voice: operator` also reads `voice.md` at the Bureau root, if it exists, and drafts the text other people will read
   in that voice: the persona decides what to say, the voice how it sounds, inside the repo's own template. A subagent that drafts gets it in its prompt.
2. Do the work as that persona. When the step reads a registered repo's code, load its rules first — a worktree if one
   exists, else `python3 hooks/rules.py desk/<card-id> <repo>` on the registered clone — and follow them, including a
   loaded rule's pointer to a doc that governs the area being read or planned. `read-only` personas run as a read-only
   subagent (their prompt has the persona, `card.md`, the prior artifacts, and the repo rules output). `writer` personas
   work in this session.
   A `project` card (parent): its `run` step spawns child cards and runs each ready child's current step as a background subagent
   (one per child step), as this loop does for a normal card; a child's gate is approved by the human with `/approve <child-id>`.
3. A step that writes code: create the worktree with `python3 scripts/worktree.py desk/<card-id> <repo>` (repo is a name in
   `repos.yaml`), then load the rules with `python3 hooks/rules.py desk/<card-id>/worktrees/<repo>` and follow them. Edits are
   denied by a hook until both that and the earlier approvals are in place; if denied, do what the message says, never route around it.
4. Write the step's artifact to `desk/<card-id>/<step-id>.md` (short; evidence and logs by path).
5. `python3 scripts/desk.py finish desk/<card-id>`.
   - Gate `none`: the step advanced; continue with the next.
   - On `review`, the card's `go_back` setting (`/setup-bureau`) may send it back: `current` is the code step again and
     the Next block says `continuing with <step>` and its `Auto:` row names the round. Redo that step on the findings in `review.md`, then review again.
   - Gated: `awaiting` is set. Summarize the artifact in a few lines with its path, then paste the **Next** block `finish` printed.
     **Stop.** Do not write `approvals.json` and do not call `advance` until the user has approved.
6. Human outcomes at a gate: `/approve` → the approve skill advances (on a `loop` step it approves the round and the step stays current; `/approve done` ends the loop). Feedback → `python3 scripts/desk.py revise desk/<card-id> '<feedback>'`
   and redo the step: it moved `<step>.md` to the file its `Previous:` row names, so write a new `<step>.md`. "Go back to X" → `desk.py reject desk/<card-id> <step> '<reason>'`.
   Add or skip steps on request: `desk.py add desk/<card-id> <after-step> '<step-json>'`, `desk.py skip desk/<card-id> <step>`.
7. When `current` is `done`: summarize what was delivered and where (worktree paths, branches, PR link from `pr.md`, for a `reply` card the replies posted, or for a `review-comments` card the review link in `review-comments.json`). If `pr.md` exists with no `## Opened` section, the PR was not opened: run `python3 scripts/pr.py desk/<card-id>` (it works on a done card). If `reply.json` has entries without `"posted": true`, run `python3 scripts/reply.py desk/<card-id>` instead; if `review-comments.json` has no `posted`, run `python3 scripts/post_review.py desk/<card-id>`.

Resume: if `awaiting` is set and `approvals.json` has it, run `desk.py advance` (for `pr`, run `python3 scripts/pr.py desk/<card-id>` first; for `reply`, run `python3 scripts/reply.py desk/<card-id>` first; for `review-comments`, run `python3 scripts/post_review.py desk/<card-id>` first); if not approved, show the artifact and end with the block `python3 scripts/desk.py next desk/<card-id>` prints.

## Next block

Every `/work` and `/approve` reply ends with a **Next** block, just before the location block. Once a run has started, paste
the last block `desk.py finish` or `desk.py advance` printed, or run `desk.py next desk/<card-id>` (read-only) when this reply ran
neither (resume, a failed `/approve`). At a gate it has one row each: `Card`, `Steps` (a `[x]`/`[ ]` checklist of the workflow), `Review` (the artifact), `Questions`
(the short labels of its `## Open questions`, or `none`), `Approve` (what `/approve` starts), `Feedback` and `Go back`, plus `Finish` on a loop step.
Otherwise write it in the same shape from this table, rows `Card`, `Steps`, `Run`, `Needed`; `Needed` lists the artifact's open-question
labels when there are any. A failed or blocked state names the exact command, or asks for the missing input.

| State | Run | Needed |
|---|---|---|
| Intake done / workflow proposed | reply "ok", or name a workflow | confirm or edit the steps: add, skip, reorder, change a gate, persona or voice |
| Validity is not `valid` or `real bug` | none | continue, close the card, or fix the card text |
| Step blocked (hook denied an edit, no card awaiting) | the command the error names | what the error says is missing |
| Fetch failed or tool missing | none | paste the ticket text |

## Rules

- Tracker writes (comments, status changes, creating issues) need the human's explicit approval first. Opening a PR is approved by `/approve` on the `pr` step (no second confirmation); `scripts/pr.py` opens it as a draft. Posting replies on an existing PR is approved by `/approve` on the `reply` step; `scripts/reply.py` pushes and posts. Posting a review on a PR you review (`peer-review`) is approved by `/approve` on the `review-comments` step; `scripts/post_review.py` posts it, never pushes. Merging is the human's.
- When Bureau itself gets in the way (a gate denial, a script refusing, a workflow shape it can't run) and the backlog
  view has a matching issue, work around it as usual, name it to the user ("known limit, see #N"), and log it:
  `python3 scripts/backlog.py hit <N> desk/<card-id> '<what was hit>'`. Run `cd <Bureau root>` as its own command first if
  the shell may be in a worktree (the gate does not follow a `cd` chained to `backlog.py`). It comments on the issue only
  if the card's `issue_comments` setting is on. No matching issue: say so; do not file one unasked.
- Status updates in tracker comments are summaries, not logs. Draft every tracker comment in `voice.md` if it exists, as a `voice: operator` step would.
- End each reply with where work landed: Bureau path, card folder, worktree and branch, committed or not.
