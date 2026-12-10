# Bureau

Bureau runs a work item (a Jira ticket, a GitHub issue, a Sentry issue, a pasted user story) through a **workflow**: an ordered list of steps such as plan, build, review and PR. Each step is done by a **persona** (architect, staff engineer, QA…), and any step can be a **gate**, meaning the agent stops and waits until you approve.

It runs inside a [Claude Code](https://claude.com/claude-code) session. There is no database and no web service: it is a folder of skills, markdown files, a few small Python scripts and five hooks. An optional read-only local viewer, `scripts/ui.py`, shows your cards in a browser (see [Viewing cards](#viewing-cards)).

```
you:    /work https://github.com/acme/shop/issues/412
bureau: [reads the issue, shows a short overview, proposes the "bugfix" workflow]
you:    looks good
bureau: [reproduces the bug, writes a plan, stops]  → you read plan.md, then type /approve
bureau: [creates a worktree, writes the failing test and the fix, stops]  → /approve
bureau: [updates docs, reviews the diff with a read-only QA persona, stops]  → you read review.md, then /approve
bureau: [drafts the PR, stops]  → /approve
```

What you get:

| Tool | Use it to |
|---|---|
| `/work <ref>` | Start or resume a card and run its workflow |
| `/approve` | Pass a gate (only you can; the agent cannot) |
| `/archive <card-id>` | Move a finished card out of `desk/` into `desk/.archive/` and remove its worktrees |
| `/consult` (in plain words: "ask the architect…") | Get a persona's advice on the current card |
| `/issue` (in plain words: "write an issue for this") | Draft a GitHub issue and file it after you approve |
| `/tune-voice` | Teach Bureau how you want PRs, replies, issues, ticket comments and documents to read (see [Your voice](#your-voice)) |
| `/setup-bureau` | Answer a short questionnaire to skip the build gate, let review send the card back on its own, or comment on known Bureau issues a card hits (see [Standing settings](#standing-settings)) |
| `scripts/ui.py` | Watch your cards in a read-only browser page |
| Hooks | Refuse code edits before the gate, the repo rules and card ownership are in place |

## Contents

- [Requirements](#requirements)
- [First steps](#first-steps)
- [Your first run](#your-first-run)
- [How it works](#how-it-works)
- [What is enforced, and what is not](#what-is-enforced-and-what-is-not)
- [Customizing](#customizing)
- [Files and layout](#files-and-layout)
- [Viewing cards](#viewing-cards)
- [Troubleshooting](#troubleshooting)
- [Tests](#tests)
- [Contributing and support](#contributing-and-support)
- [Status and limits](#status-and-limits)
- [License](#license)

## Requirements

| Needed | For |
|---|---|
| [Claude Code](https://claude.com/claude-code) | Runs the skills and hooks. Needs hook support: `PreToolUse`, `UserPromptSubmit` and `SessionEnd` |
| `python3` (standard library only) and `git` | The hooks and scripts |
| `gh` (GitHub CLI), logged in | Reading GitHub issues and PRs, opening draft PRs |
| `acli` (Atlassian CLI), logged in | Reading Jira work items. Optional, and not yet exercised (see [limits](#status-and-limits)) |

Bureau runs on Linux. Card ownership (see [How it works](#how-it-works)) finds the `claude` process through `/proc` (`hooks/sessions.py`), so on macOS that lock does not work (`/work` prints a warning); the rest is untested there. Windows is untested.

> **Warning.** Bureau lets an AI agent edit code in a git worktree and open draft PRs under your `gh` login. The gates stop it between steps, but they are not a sandbox: read [what is enforced, and what is not](#what-is-enforced-and-what-is-not) before you point it at a repo you care about, and review every diff.

## First steps

1. **Clone Bureau and enter it.** You start Claude Code from this folder, because that is where the hooks and skills load from.

   ```sh
   git clone https://github.com/rbarbaresco/bureau.git
   cd bureau
   ```

2. **Register your repositories.** Bureau never clones for you. It creates worktrees (extra working folders of a repo, each on its own branch) from clones you already have (it also adds `.coverage*` to each clone's `.git/info/exclude`, so a killed test run cannot block a push). Tell it where they are:

   ```sh
   cp repos.yaml.sample repos.yaml
   ```

   Then edit `repos.yaml`:

   ```yaml
   repos:
     shop:                       # the name you use for the repo in workflows
       path: ~/code/shop         # an existing clone
       base: main                # new worktrees start from origin/main, fetched first
     shop-api:
       path: ~/code/shop-api
       base: develop
       test: npm test            # optional: the command a read-only step (review) may run in the worktree
   ```

   `repos.yaml` is gitignored, because it holds paths from your machine. A repo can be listed under any name, and a card can use several.

3. **Log in to the tools you will use.** `gh auth status` and, for Jira, `acli jira auth status` (log in with `acli jira auth login`). If a tool is missing, you can always paste the card text instead.

4. **Start Claude Code in the Bureau folder.**

   ```sh
   claude
   ```

   Project hooks load automatically. If Claude Code asks whether to trust the folder and its hooks, review `.claude/settings.json` (five hook entries, each calling a script in `hooks/`) and accept.

5. **Check that the gates are active.** In the session, run `/hooks` and confirm you see `PreToolUse` (1), `UserPromptSubmit` (2 commands) and `SessionEnd` (1).

## Your first run

Start with something small and low risk, such as a typo or a failing test in a repo you registered.

```
/work <ref> [workflow]
```

`<ref>` can be:

| You give | Bureau does |
|---|---|
| A GitHub issue or PR URL, `owner/repo#123`, or `repo 123` | Reads it with `gh`. The card id is `repo-123` |
| A Jira key (`SHOP-42`) or URL | Reads it with `acli` |
| A Sentry link | Uses a connected Sentry tool if you have one, else asks you to paste the issue |
| Pasted text | Uses it as the card. A short card id is made from the title |
| An existing card id (or `owner/repo#123` / `repo 123` for `repo-123`) | Resumes that run where it stopped |

What happens next:

1. **Intake.** The card is saved to `desk/<card-id>/card.md`.
2. **Overview.** You get about ten lines: what the card is about and why it was raised, whether the card still holds (valid, already fixed, nitpick…), what is asked, acceptance criteria, what is unclear, the likely repo, size and risk.
3. **Workflow.** Bureau picks the best match from `workflows/` and says why, or proposes a custom step list. You accept it or edit it ("skip review", "add a design step before plan", "make plan use the architect"). Nothing starts until you confirm.
4. **The run.** Bureau does one step at a time and writes an artifact for each (`plan.md`, `fix.md`…). At a gated step it stops, summarizes the artifact and waits.
5. **At a gate you have three answers:**

   | You type | Result |
   |---|---|
   | `/approve` | The gate is recorded and the run moves to the next step (on a looping step: the round is approved and the step runs again) |
   | `/approve done` | On a looping step (`loop: true`): approves the last round and moves on; earlier rounds are kept as `<step>.round-N.md`. Elsewhere, the same as `/approve`. Only the `/approve` line is read: a card id or `done` on a later line is ignored |
   | Feedback in plain words | The same step runs again; the old artifact is kept as `plan.v1.md` and your words as `plan.feedback-1.md`; the Next block names the kept copy (`Previous:` row) until a new `plan.md` is written |
   | "Go back to plan, the approach is wrong" | The run returns to that step; later approvals are cleared and your reason is kept as `reject-1.md` |

Every `/work` and `/approve` reply ends with a **Next** block (`next_block` in `scripts/desk.py`), one fact per row. At a gate: `Card` (card, workflow, step N of M), `Steps` (a `[x]`/`[ ]` checklist of the workflow), `Review` (the artifact to read), `Questions` (the short labels of its `## Open questions`, or `none`), `Approve` (the `/approve <card-id>` command and what it starts: the next step with its persona, voice and gate, plus the push and draft PR for `pr` or the posted replies for `reply`), `Feedback` and `Go back`, plus `Finish` (`/approve <card-id> done`) on a loop step, waiting or current between rounds. Once a run has started, `desk.py finish`, `advance`, `revise` and `reject` print it, and `desk.py next <card-dir>` reprints it without changing anything (on resume, or after a failed `/approve`). While the step being redone has no new `<step>.md`, a `Previous` row names the newest kept copy (`<step>.vN.md` or `<step>.round-N.md`). The `work` and `approve` skills write it in the states before a run or when a command fails.

To continue a run in a new session, run `/work <card-id>` again. It resumes at the current step. A card has one owner session at a time (see [How it works](#how-it-works)), so the resume is refused while another live session holds it.

### Asking a persona for advice

At any point, ask in plain words: *"Ask the architect whether this belongs in the monolith."* The `consult` skill runs that persona as a read-only subagent and saves the answer as `desk/<card-id>/consult-architect-1.md`. A consultation never moves the run forward.

### Drafting an issue

Describe a problem or an idea ("write an issue for this") and the `issue` skill drafts a GitHub issue in the house style (a `**Short:**` paragraph of 2–3 lines, Problem, then Expected, To verify or Question). It shows you the draft, and files it with `gh` only after you approve. The short paragraph is what [Bureau's backlog view](#bureaus-own-backlog) reads, so it goes on every issue.

### Bureau's own backlog

Every `/work` overview includes a **Bureau backlog** line: for a card on Bureau itself, the open issues it overlaps; for a card in any repo, the known Bureau limits or planned fixes that bear on it. When Bureau gets in the way during a run (a gate denial, a script that refuses) and an open issue already covers it, the agent works around it, tells you "known limit, see #N", and logs the hit.

`python3 scripts/backlog.py` prints the view: each open issue's number, title, labels and `**Short:**` paragraph (title only when the issue has none), never the full body or comments. It is cached in `desk/backlog.md` and rebuilt with `gh issue list` when it is over a day old; if `gh` fails, the old copy is shown with its age. Hits go to `desk/backlog-hits.jsonl` (issue, card, date, what was hit), and `python3 scripts/backlog.py summary` ranks the open issues by hit count. Both files are under the gitignored `desk/`. `hit` refuses an issue number that is not in the view; with no view at all (offline, never fetched) it logs the hit unchecked and posts nothing. With the `issue_comments` [standing setting](#standing-settings) on, each hit is also posted as a comment on the issue: "Hit again on <card>: <what>" for a card whose only worktree is `bureau`, only the date for any other card, since Bureau's repo may be public.

### Your voice

Personas decide what a step says. How it sounds is yours: run `/tune-voice` once and Bureau writes `voice.md` at its root, a short file of rules for each kind of text other people read (PR descriptions, review comments and replies, issues, ticket comments, documents), plus examples you like. Steps with `voice: operator` apply it on top of their persona, inside the repo's own template; the shipped `pr`, `reply`, `review-comments` and `publish` steps have it, and the `issue` skill and tracker comments use it too. Without `voice.md` nothing changes.

`/tune-voice` reads your global instruction files first (`~/AGENTS.md` and the like) and only adds what they don't cover. It asks which sources to learn from: past Claude Code sessions (`scripts/voice_samples.py` pulls the messages you typed, each with the draft it answered, from `$CLAUDE_CONFIG_DIR/projects`, skipping Agent SDK runs), your GitHub PRs and comments, Jira, or any connected tool such as Slack or email. One read-only subagent reads each source and proposes rules; it then asks about the gaps and writes only the rules you confirm. Run it again to refine, or `/tune-voice <one change>` for a single rule. `voice.md` is gitignored, like `repos.yaml`.

### Standing settings

Decisions you may make the same way on every card can be set once. Type `/setup-bureau` and Bureau answers with a numbered questionnaire, built from `bureau.template.json`: each setting, what it does, lettered options, your current value and a suggestion. Answer with the numbers and letters, any subset:

```
/setup-bureau 1a 2c 3b
```

| Setting | What it does | Default |
|---|---|---|
| Auto-advance from the code step | `build` (or `fix`) has no gate: docs and review run straight after it. The `review` and `pr` gates stay yours | off |
| Automatic go-back from review | When review's `Highest severity:` line is at or above the level you pick, `desk.py finish` sends the card back to the code step itself, recorded as `reject-N.md` with `auto:`. Below it, or with this off, review stops at its gate as usual | off |
| Automatic go-back rounds | How many automatic go-backs before review stops at its gate for you | 4 |
| Comment on known Bureau issues | Each [backlog](#bureaus-own-backlog) hit is also posted as a comment on the issue: your standing approval for that one kind of tracker write. The local count runs either way | off |

The answers go to `bureau.json` at the Bureau root (gitignored). Only the `UserPromptSubmit` hook `hooks/setup.py` writes it, from the line you type; the gate hook denies the agent's own writes. A card copies the settings into its `state.json` when it starts, so a change applies to new cards only, and `workflow.py show` marks an auto-advanced gate `none (auto)`. With go-back on, the Next block's `Auto:` row shows the round right after an automatic go-back (`go-back, review found medium (round 1 of 4)`), and at the review and pr gates the rounds used of the limit and why it stopped: `clean review`, `below <threshold>` or `limit reached`.

## How it works

**Card.** The thing you are working on. Its source of truth is the tracker; Bureau holds a copy in `card.md`.

**Workflow.** A markdown file in `workflows/` listing steps. Six ship with Bureau:

| Workflow | Use when | Steps (gates in bold) |
|---|---|---|
| `bugfix` | A defect you can reproduce or locate in one repo | **plan** → **fix** → docs → **review** → **pr** |
| `task` | A well-defined story in one repo | understand → **plan** → **build** → docs → **review** → **pr** |
| `small` | A small, low-risk change in one repo with an obvious approach (docs, config, renames) | **understand** → **build** → **review** → **pr** |
| `pr-review` | Your own open same-repo PR with review comments to triage and apply (`/work <repo> pr <n>`) | **triage** → **fix** → docs → **review** → **reply** |
| `peer-review` | An open PR you review: a teammate's, or any from a fork; no worktree, no commits, no push | **review** → **review-comments** |
| `project` | A source already split into several tasks (sub-issues, a task list): one child card per task | **intake** → **run** (loop) |

In `small`, `understand` replaces the separate plan: your approval there is what allows code to be written.

**Whose PR.** For `/work <repo> pr <n>`, Bureau compares the PR's author with your `gh` login (`gh api user`). Your own same-repo PR gets `pr-review`, which can commit to and push its branch. Anything else (a teammate's PR, or any PR from a fork) gets `peer-review`, which only reads the PR and posts one review after you approve the drafted comments. To change a teammate's same-repo branch anyway, name `pr-review` when you start the card; forks stay review-only, because Bureau cannot push to them.

**Docs step.** In `bugfix`, `task` and `pr-review`, a `docs` step (persona `journalist`) follows the code step: it updates the README, docs and instruction files the change makes stale and commits, or writes `Docs: none needed, <reason>` in `docs.md`. It writes code but has no gate of its own: it runs only after the code step is approved, and its commits are in the diff QA reviews and you approve at the `review` gate (in `pr-review`, `reply.md` lists them before `reply` pushes). The review step ranks a stale doc as a finding. `desk.py` refuses a step list where a code step with no gate has no gated step after it. `small` keeps docs inside `build` (a docs-only change skips it). No hook checks it.

**Step catalogue.** `steps/` holds one file per step: the shipped workflows' steps plus ones no workflow uses yet (`reproduce`, `research`, `migration`, `human-review`, `publish`, `followup`). Each has a `use_when`; `python3 scripts/workflow.py steps` lists them. Bureau reads it when it proposes a custom workflow or an extra step. Workflows keep their own copy of each step's text, so a workflow can word a step for itself; the catalogue is reference, not included.

**Step.** Has a persona, an optional voice (`voice: operator`, see [Your voice](#your-voice)), a gate (`none` or `approve`; `approve+check` is accepted but behaves exactly like `approve`, `scripts/desk.py:20`) and, for steps that edit code, `writes_code: true`. A gated step can set `loop: true` to repeat: each `/approve` approves one round and keeps the step current, and `/approve done` (or `/approve <card-id> done`) approves the last round and moves on. `done` is ignored on a step that does not loop, and it is reserved: no card can be named `done`. Any gated step can loop: use it when every round needs its own approval (a `publish` step where you approve each version that goes out), not for ordinary feedback, which already redoes a step.

**Persona.** A markdown file in `personas/` describing a role: what it cares about and how it reports. `writer` personas work in your session. `read-only` personas run as subagents that cannot edit files. Shipped: `architect`, `staff-engineer`, `qa`, `journalist`, `prompt-engineer`.

**Card ownership.** One live session owns a card. `/work <id>` from a second session is blocked and there is no override: close the first session. An owner that ended (`hooks/session_end.py`) or died (its process is gone) is taken over, and you see "Took over…". The claims are an append-only log in `desk/<card>/sessions.jsonl`, written only by hooks (`hooks/owner.py` on `/work`, `hooks/session_end.py` on exit; both use `hooks/sessions.py`), with `sessions.lock` serializing the writes. The gate also denies edits from any session that does not own the card.

**Desk.** One folder per card, never committed:

```
desk/SHOP-42/
  card.md            the card, as read from the tracker
  workflow.md        this run's own copy of the workflow
  state.json         where the run is: current step, awaiting approval
  approvals.json     which gates you approved (written only by the /approve hook)
  ack.json           which repo rules were loaded (written by hooks/rules.py)
  plan.md fix.md     one artifact per finished step
  plan.v1.md         an artifact replaced by a redo
  plan.feedback-1.md your feedback that caused the redo (desk.py revise)
  review.round-1.md  an approved round of a looping step
  reject-1.md        why you sent the run back to an earlier step (desk.py reject; "auto:" when review did, see Standing settings)
  consult-architect-1.md  an answer from /consult
  sessions.jsonl     which session owns the card (written by hooks)
  sessions.lock      lock file for sessions.jsonl
  worktrees/shop/    the git worktree where code is written, on branch bureau/SHOP-42
```

**Division of labour.** The tracker owns *what the work is*. The desk owns *where the run is*. Bureau writes to the tracker (comments, status, new issues) and opens PRs only after you approve (`/approve` on the `pr` step runs `scripts/pr.py`; on the `reply` step of `pr-review`, `scripts/reply.py` posts the replies; on the `review-comments` step of `peer-review`, `scripts/post_review.py` posts the review). PRs are drafts. Merging is always yours.

## What is enforced, and what is not

Instructions in `AGENTS.md` are a request. Hooks turn the three most important ones into rules the agent cannot skip.

**1. No code before the gate.** A `PreToolUse` hook (`hooks/gate.py`) denies edits inside a card's worktree unless the current step writes code and every earlier gated step is approved. Only a prompt you type (`/approve`, handled by the `UserPromptSubmit` hook `hooks/approve.py`) can approve, so the agent cannot approve itself. The one standing approval is `bureau.json` ([Standing settings](#standing-settings)), written only by `hooks/setup.py` from your `/setup-bureau` line; `gate.py` denies the agent's writes to it. `gate.py` also denies a Bash command that runs a prompt hook from Bureau's `hooks/` folder (`approve.py`, `setup.py`, `owner.py`, `session_end.py`; a target repo's own `setup.py` is not one), so the agent cannot pipe a fake prompt into one. Like the file checks, this matches the command's text, so it stops an accidental run, not a deliberate one: quote splitting (`set''up.py`), a glob (`setu?.py`), `python3 -m setup`, a heredoc or `python3 -c` script, a copy of the file, or a name assembled at run time all get past it.

**2. No code before the repo's rules are read.** The same hook denies edits until `hooks/rules.py` has been run for that worktree. It prints and records a hash of:

- the Bureau `AGENTS.md`;
- the `AGENTS.md` and `CLAUDE.md` of the original clone's parent folders, which a worktree under `desk/` would otherwise lose (for example a team-wide rules file one level above the clone);
- the repo's own `AGENTS.md` and `CLAUDE.md`, with their `@imports`.

If any of those files change, the hash no longer matches and the rules must be loaded again. Subagents run through the same hook. The loader also takes the card folder and repo name (`python3 hooks/rules.py desk/<card> <repo>`): with no worktree yet it reads the registered clone, so the read-only steps that read, research or plan against the repo load its rules first, and a loaded rule's pointer to a doc is followed when it governs the area being read or planned.

**3. One session per card.** The same hook (`hooks/gate.py`) denies any edit or non-read-only Bash command on a card that another live session owns, or that has no live owner (run `/work <id>` to take over). `desk.py list` and `desk.py next` count as read-only, alone or in a chain of read-only commands without a `cd` (after a `cd`, a relative `scripts/desk.py` may be another file). The one `cd` the gate follows is a single leading `cd <absolute path> &&` before one Bureau script call. See *Card ownership* above.

**After the last step.** When a card is `done`, the gate denies every code edit in the worktree ("Card is done: no more code changes"). The PR is opened by `scripts/pr.py`, which `/approve` on the `pr` step runs. It pushes the branch without force, opens a draft PR, and refuses a worktree with uncommitted changes, so commit during the code step. In `pr-review`, `/approve` on `reply` runs `scripts/reply.py` instead: it pushes the card's commits to the PR's head branch (no force) — the branch's own PR, or the PR linked in `card.md` when the branch is on no PR of its own — and posts `reply.json`. With no worktree (triage applied nothing, `fix` skipped) it skips the push and posts to the first `github.com/<owner>/<repo>/pull/<n>` link in `card.md`. In `peer-review`, `/approve` on `review-comments` runs `scripts/post_review.py`: it refuses if the PR's head moved since the draft, then posts `review-comments.json` as one review and records its link. All three retry a `gh` or `git push` call twice (1s, then 2s) on a transient network error (a timeout, a reset, a DNS or TLS failure, HTTP 502/503); a call that posts a comment or review retries only when the request never reached GitHub, so it cannot post twice. Any other error stops the script at once. These scripts and `archive.py` run wherever the shell was left, including inside the card's worktree, as `cd <bureau> && python3 scripts/pr.py desk/<card>` (the form the skills use) or with absolute paths for both script and card. The gate does not count them as writes to that worktree, because each checks its own step and approval; for that to hold, the card must be a real folder directly under Bureau's `desk/` (a folder elsewhere could carry a forged `approvals.json`). From a worktree, a relative script or card path names the worktree's files, so it is denied, and the denial shows the `cd <bureau> &&` form. The gate compares paths as written: a `..` or a symlink in the script path, the `cd` folder or the card is refused, since bash and python resolve those again when the command runs and the target could change in between.

**A follow-up that needs the PR number.** Some repos want an entry (a changelog fragment) named after the PR number, which exists only once `pr` is approved. The gate does not make an exception for that. Add a gated code step after `pr` (`steps/followup.md`): `desk.py add desk/<card> pr '{"id":"followup","gate":"approve","persona":"staff-engineer","writes_code":true}'`. After `/approve` on `pr`, the card moves to `followup` instead of `done`; the agent reads the PR link from `pr.md`, makes the change, commits and pushes (no force), and you `/approve` once more. `pr.py` pushes only once, so the step pushes itself. Without that step, such an edit is yours to make after the PR opens.

**What these do not cover.** Be clear about the limits:

- Bash is gated with a read-only allowlist, the `READ_ONLY` pattern in `hooks/gate.py` (it also lets the rules loader and `scripts/worktree.py` run), and `WRITES` denies the write options of commands it allows (`find -delete`, `sort -o`, `git fetch a:b`). A deliberate evasion, such as a script that writes files, can slip through. Two known gaps in `find`, `sort`, `sed`, `awk`, `uniq`, `git fetch`, `git branch` and `git -C <dir>`: a variable at the start of a word can hold options or extra arguments (`X=-i; sed -n 1p $X`), and so can a glob that matches a file named like an option. Any other `$` (`-de$@lete`, `"-de"$X`, `${X:--i}`), brace lists (`-{delete,print}`, `git -C {.,commit}`) and `~+`/`~-`/`~0` are denied there.
- The agent can edit `state.json`, for example to fake the current step. This protects against skipped steps and forgetfulness, not against a hostile agent.
- On steps that do not write code, any Bash command outside the allowlist that touches the worktree is denied, except the repo's `test:` command from `repos.yaml`. That command is not sandboxed: any arguments are allowed, and tests can run code and write files in the worktree.

## Customizing

### Add a workflow

Create `workflows/<name>.md`:

```markdown
---
name: discovery
use_when: Time-boxed investigation of an unknown; the output is a recommendation, not code.
---
## investigate
persona: architect
gate: none

Read card.md and the relevant code. Write investigate.md: options, evidence, what is still unknown.

## recommend
persona: architect
gate: approve

Write recommend.md: one recommendation, its trade-offs, and what you would do next.
```

Rules: each `## heading` is a step id, unique within the file. Optional lines before the instructions: `persona:`, `gate:` (`none` or `approve`), `writes_code: true`, `loop: true` (gated steps only), `voice: operator` (steps that draft text for other people). `use_when` is what Bureau reads to pick a workflow, so write it as a short rule that also says when *not* to use it. Check it with:

```sh
python3 scripts/workflow.py show discovery
python3 scripts/workflow.py list
```

### Add a step

Create `steps/<id>.md`: the workflow format with one step, whose `name` is the step id (the file name too):

```markdown
---
name: security-review
use_when: ... and when not to use it.
---
## security-review
persona: architect
gate: approve

Instructions.
```

`python3 -m unittest discover tests -p test_workflow.py` checks it parses.

### Add a persona

Create `personas/<name>.md`; the file name must match `name`:

```markdown
---
name: sre
description: Checks operability: alerts, rollout, rollback, failure modes.
mode: read-only
---
You are an SRE reviewing a change before it ships. Check ...
```

`mode` is `writer` or `read-only`. A step that writes code must use a `writer`. You can also describe a persona on the fly ("review this as a security engineer"); Bureau saves it in that card's folder and offers to promote it to `personas/`.

### Change a run while it is going

Say it in plain words: skip a step, add one after another, change a gate. Bureau applies it with `scripts/desk.py add` and `skip`; you can run those yourself too (`python3 scripts/desk.py` prints the usage).

### Try a Bureau branch or PR before it is merged

A branch that is open in a card's worktree cannot be checked out again in the main checkout (git allows one checkout per branch). To run real tickets on it, make a detached copy (a checkout on a commit, not a branch) from the main checkout:

```sh
python3 scripts/trial.py 91   # a PR number; or a branch (bureau/bureau-88) or a commit
cd ../bureau-trial-91 && claude      # the hooks and skills come from that branch
```

The copy links its `desk/`, `repos.yaml`, `voice.md` and `bureau.json` to the real ones, so cards, config and claims are shared with the main checkout. `git status` there shows `desk/.gitkeep` as deleted and `desk` as untracked (and `voice.md`, on a branch from before it was gitignored); that is the link, so do not `git add -A` there. Remove it with `git worktree remove ../bureau-trial-91`. Run the script from a checkout that has it (`main` once this is merged), not from a card's worktree.

### Keep local files out of the public repo

Anything personal (a persona with your company's conventions, a private workflow) can go in `personas/` or `workflows/` under a name you add to `.git/info/exclude`. Your voice and settings already stay local: `voice.md` and `bureau.json` are gitignored.

### Project cards: a list of tasks run in parallel

When the work already comes split (sub-issues of a GitHub issue, a markdown list), use the `project` workflow. `intake` writes `tasks.md` in the parent card: one row per task with its repo and what blocks it, each blocker marked `stated` (the source says so) or `inferred` (Bureau worked it out). Only the first table is read (notes can follow it), and an edge is `-` exactly when a task has no blockers. You correct the table and approve. `run` then creates one `task` card per row under `desk/<parent>/<parent>-<id>/` (`scripts/project.py spawn`) and starts a background subagent for each child that is ready, one subagent per child step. A child stops at its gates like any card; you approve it from the parent session with `/approve <child-id>` (a bare `/approve` only matches cards the session owns, and children are not claimed). `desk.py next` on the parent lists every child with its step, what it awaits and whether it is ready, waiting or merged.

A child is merged when `gh pr view` says so for the PR link in its `pr.md`; the tracker's blocked-by is only read at intake. Each child branches from the default branch and opens its own draft PR, so a task that needs another task's code waits until that PR is merged. Two tasks that edit the same file should have a blocking edge. Not built: a shared integration branch, a manual "mark merged" command, a Jira source.

## Files and layout

| Path | What |
|---|---|
| `.claude/skills/work` | `/work`: intake, overview, workflow choice, the run loop |
| `.claude/skills/approve` | `/approve`: continues after the hook has recorded your approval |
| `.claude/skills/archive` | `/archive`: runs `scripts/archive.py` on a done card |
| `.claude/skills/consult` | Ask a persona a question about the current card, or a standalone one with no card |
| `.claude/skills/issue` | Draft a GitHub issue in the repo's house style, file it after you approve |
| `.claude/skills/tune-voice` | `/tune-voice`: create or refine `voice.md` from your sources and answers |
| `.claude/skills/setup-bureau` | `/setup-bureau`: shows the questionnaire the hook printed |
| `.claude/settings.json` | Registers the five hooks |
| `hooks/gate.py` | Denies code writes until the gate, the rules and card ownership are satisfied |
| `hooks/rules.py` | Collects and acknowledges the repo's instruction files, from the worktree or the registered clone |
| `hooks/approve.py` | Records `/approve` from your own prompt |
| `hooks/setup.py` | Prints the `/setup-bureau` questionnaire and saves your answers to `bureau.json` |
| `hooks/owner.py` | Claims a card for the session that runs `/work <id>`, or blocks it if another live session holds it |
| `hooks/session_end.py` | Frees the cards a session owns when it ends |
| `hooks/sessions.py` | Helper for the three above: reads and writes `sessions.jsonl` |
| `scripts/desk.py` | Card state and transitions: `init finish advance revise reject add skip list doctor` |
| `scripts/workflow.py` | Parses workflows: `list steps show start` |
| `scripts/worktree.py` | Creates a card's worktree from `repos.yaml`; `--branch <name>` checks out an existing remote branch (a PR's head), or, if another worktree has it checked out, `bureau/<card-id>` from it |
| `scripts/reply.py` | For `pr-review`: pushes the card's commits to the PR's head branch (no force; skipped with no worktree) and posts the replies in `reply.json`; never resolves threads |
| `scripts/post_review.py` | For `peer-review`: checks the PR head is unchanged, posts `review-comments.json` as one GitHub review; never pushes, never resolves threads |
| `scripts/pr.py` | Pushes the branch, opens the draft PR from `pr.md`, appends the link to it |
| `scripts/archive.py` | Moves a `done` card to `desk/.archive/` and removes its worktrees; refuses dirty or unpushed ones unless `--force`; a parent card also needs every child done |
| `scripts/project.py` | For `project`: `spawn` creates the child cards from `tasks.md`, `status` shows ready, waiting or merged |
| `scripts/trial.py` | Makes a detached checkout of a Bureau branch, PR or commit on your real `desk/` and `repos.yaml` (see [Try a Bureau branch](#try-a-bureau-branch-or-pr-before-it-is-merged)) |
| `scripts/archive.py` | Moves a `done` card to `desk/.archive/` and removes its worktrees; refuses dirty or unpushed ones unless `--force` |
| `scripts/voice_samples.py` | For `/tune-voice`: extracts the messages you typed in past Claude Code sessions, with the draft each answered |
| `scripts/backlog.py` | Bureau's open issues as a short view for `/work`; logs and ranks hits on them (see [Bureau's own backlog](#bureaus-own-backlog)) |
| `scripts/ui.py` | Read-only card viewer (see [Viewing cards](#viewing-cards)) |
| `workflows/`, `steps/`, `personas/` | The shipped workflows, the step catalogue and personas, yours to extend |
| `AGENTS.md` | Base rules loaded for every card |
| `repos.yaml.sample` | Copy to `repos.yaml` |
| `voice.md` | Your voice, written by `/tune-voice`; gitignored |
| `bureau.template.json` | The `/setup-bureau` questions: each setting's options and suggestion |
| `bureau.json` | Your standing settings, written only by `hooks/setup.py`; gitignored |
| `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md` | MIT license, how to contribute, how to report a gate bypass |
| `.github/ISSUE_TEMPLATE/` | Issue forms: bug report, idea, question |
| `desk/` | Run state, gitignored |
| `desk/.archive/` | Finished cards moved out of the live desk; hidden so the desk scans skip it |
| `tests/` | Unit tests and the end-to-end check |
| `STEPS.md` | Build log: what is done and how each step was verified |

## Troubleshooting

| You see | Cause and fix |
|---|---|
| "Repo rules for 'x' are not loaded or changed" | Run the command in the message (`python3 hooks/rules.py desk/<card>/worktrees/<repo>`). Bureau normally does this itself |
| "Loop 'x' has not ended. Only the user ends it, with /approve done." | A looping step before the code step has approved rounds but was never ended (the run was moved past it by hand): say "go back to <loop step>", then type `/approve done` at its next round |
| "Gate 'plan' is not approved" | Type `/approve` (or `/approve <card-id>` if more than one card is waiting) |
| "/approve needs exactly one awaiting card owned by this session; found N. Awaiting: … Use /approve <card-id> [done]." | Zero or several cards are waiting for this session: use one of the listed ids (keep `done` if you were ending a loop) |
| "Card x is held by session …" or "…is held by live session … there is no override" | Another live session owns the card. Close it, then run `/work <card-id>` |
| "Card x has no live owner session. Run /work x to take over." | The owner ended or died. Run `/work <card-id>` in this session |
| "approvals.json is written only by the /approve hook; sessions.jsonl only by the session hooks." | A command that names either file is denied unless every part of it is read-only (the commands in the "A read-only command is denied" row, plus `desk.py list` and `desk.py next`). Run the other part as its own command |
| "hooks/<name>.py runs only from your own prompt (/approve, /setup-bureau, /work) or session end, not from Bash." | The agent tried to run a prompt hook itself. Type the command (`/approve`, `/setup-bureau …`) instead; reading the hook with `cat` is allowed |
| "bureau.json holds the human's standing approvals; only their /setup-bureau writes it." | A write to `bureau.json` other than your `/setup-bureau` line. Type `/setup-bureau` to change the settings |
| "Step 'x' does not write code" | The run is not on a build step yet; finish the earlier steps. Non-build steps can still run the read-only commands in the "A read-only command is denied" row |
| "unknown repo 'x'" | Add it to `repos.yaml` — or let `/work` add it first: it registers a clone found as a git work tree under a registered path's parent folder, and asks when none or several match |
| "repos.yaml not found; create it with: cp …" | Run the `cp` command in the message (see Register your repositories) |
| `/approve` seems to do nothing | Check `/hooks`. The hooks load from `.claude/settings.json` only when Claude Code is started inside the Bureau folder |
| A read-only command is denied (also the cause of "does not write code" above) | Redirects other than to `/dev/null`, `$(…)`, `<(…)`, backticks, heredocs (`<<`), `$'…'`, `$"…"`, `tee` and pipes into non-allowlisted commands count as writes, and so do `sed` other than `sed -n <lines>p`, `awk` with `>`, `|`, `system`, `getline` or `@`, and `find -exec`/`-delete`. In `find`, `sort`, `sed`, `awk`, `uniq`, `git fetch` and `git branch`, so does a `$` after literal text (`"-de"$X`), a brace list (`{a,b}`) or `~+`/`~-`. Quoted `\|;&` in a pattern are fine. Simplify the command, declare the repo's `test:` in `repos.yaml` to run tests, or approve the build step first |
| Jira card cannot be read | Check the `acli` login, or paste the story text |
| A card or its worktree misbehaves after you moved the Bureau folder or renamed a card, or anything else looks off | Fix the paths in `repos.yaml`, then run `python3 scripts/desk.py doctor [desk/<card>]`. It relinks moved worktrees (`git worktree repair`) and prints one line per remaining problem with its fix. Do not rename card folders: the claim log, branch and worktree are bound to the name |

## Viewing cards

```sh
python3 scripts/ui.py [--port 8765]    # then open http://127.0.0.1:8765
```

A read-only page that lists the cards in `desk/` (and, under Archived, those in `desk/.archive/`) and shows one card's state, approvals, text, artifacts and session log. It never writes. It binds `127.0.0.1` only and rejects requests whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` (`Handler.do_GET`). It reads the files in `desk/` and `desk/.archive/`; their format is the contract.

### Archiving a card

`desk/` should hold the work in flight. Once a card is `done` (and, if it opened a PR, the PR is merged), type `/archive <card-id>`. `scripts/archive.py` removes the card's worktrees and moves `desk/<card-id>/` to `desk/.archive/<card-id>/`. It refuses a card that is not `done` (for a project card: any child that is not `done`; its worktrees are removed and checked like the parent's), one held by a live session, a worktree with uncommitted changes, or a branch that is not fully pushed. A card with no `state.json` (closed before its workflow started) is archived like a `done` one; a corrupt `state.json` is still refused. For the last two it lists what would be lost and `/archive` asks you whether to go ahead; on your yes it re-runs with `--force`, which discards uncommitted changes (unpushed commits stay on the local branch). The other refusals have no override. The local `bureau/<card-id>` branch stays. Gitignored files in a worktree (a local `.env`) are deleted with it. If a new card reuses an archived id, the viewer shows the desk card and the archived copy is unreachable from the page; keep ids unique. An archived card can no longer have its PR repaired by `scripts/pr.py`, which needs the worktree.

## Tests

```sh
python3 -I -m unittest discover -s tests   # unit tests, no network, a few seconds
tests/e2e_canary.sh                         # real `claude -p` runs; costs a few model calls
```

The end-to-end script builds a throwaway Bureau copy and checks that a write is refused before the rules are loaded, that rules from both the repo and a parent folder then reach the model, and that raw `/approve` and `/setup-bureau` prompts reach their hooks. Run it again after upgrading Claude Code, since the hooks depend on its behaviour. Set `E2E_MODEL` to change the model. The unit tests point the hooks at a temporary setup with `BUREAU_DESK`, `BUREAU_REPOS` (a `repos.yaml`) and `BUREAU_CLAUDE_PID` (a stand-in `claude` process); you do not need them otherwise.

## Contributing and support

The most useful thing you can do is use Bureau on a real task and tell us how it went. Issues and pull requests are welcome too; Bureau is early work and maintained by one person, so replies are best-effort. See [CONTRIBUTING.md](CONTRIBUTING.md) for the branch and test flow.

- **Questions and bugs:** open an issue on this repo (the Issues tab has forms for a bug, an idea and a question), or let `/issue` draft it (see [Drafting an issue](#drafting-an-issue)). It works when Claude Code is started in your Bureau checkout, and files into the repo you name, else the current one, so say `rbarbaresco/bureau` when you mean this one.
- **Security:** report a way around the gate hooks privately, see [SECURITY.md](SECURITY.md).

## Status and limits

- **Claude Code only.** The files are plain markdown and Python, so Cursor and Codex adapters are possible later; none exist.
- **Single repo per card in practice.** `repos.yaml` and the desk allow several repos per card, but the shipped workflows assume one.
- **Not built yet:** splitting one unbroken ticket into tasks for `project` (#87), Sentry intake without a pasted issue, a trial on a real production card.
- **Tested with real sessions:** pasted stories, GitHub issues, the full plan → fix → review → PR-draft loop on a scratch repo. Jira intake through `acli` has not been exercised.
- Early work: expect rough edges, and read `STEPS.md` for what has been verified.

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Rodrigo Barbaresco.
