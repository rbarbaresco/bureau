#!/usr/bin/env python3
"""Card state: create and read desk/<card>/state.json.

Usage: desk.py init <card-dir> '<steps-json>'
       desk.py list [desk-dir]
       desk.py finish|advance|next <card-dir>
       desk.py revise <card-dir> '<feedback>'
       desk.py reject <card-dir> <to-step> '<reason>'
       desk.py add <card-dir> <after-step-id> '<step-json>' | skip <card-dir> <step-id>
       desk.py doctor [card-dir]

finish: current step is done; a gated step then waits (`awaiting`) for the human's /approve.
finish, advance, next, revise and reject print the human's Next block (state, command to run, what /approve starts); next changes nothing.
advance: moves on once the awaiting step is approved (approvals.json is written only by the hook), or once the
current loop step has `done` recorded between rounds.
doctor: one line per problem on a card (every active card if none given), each naming its fix; exits 1 if any
is left. Its only write is relinking worktrees whose paths moved (git worktree repair, idempotent).
A step is {"id", "gate": none|approve|approve+check, "persona"?, "voice"?, "writes_code"?, "loop"?}.
finish on review: with the card's go_back setting (bureau.json, snapshot in state.json) and review.md's
`Highest severity:` at or above it, rejects back to the code step itself (reject-N.md "auto:"), up to go_back_rounds.
loop: a gated step that repeats. /approve approves a round (artifact kept as <step>.round-N.md, step stays current);
/approve done (recorded as "done") approves the last round and advances.
"""
import json
import os
import re
import subprocess
import sys

import worktree

GATES = ("none", "approve", "approve+check")
VOICES = ("operator",)  # operator -> voice.md at the Bureau root, written by /tune-voice
SEVERITIES = ("nit", "low", "medium", "high")  # review.md's `Highest severity:` line, lowest first
# bureau.json: the human's standing settings, written only by hooks/setup.py (/setup-bureau); questions in bureau.template.json
SETTINGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bureau.json")


def validate_steps(steps, run=False):
    """run=True for a card's full step list (init, add); a catalogue step is checked alone."""
    if not isinstance(steps, list) or not steps:
        raise ValueError("steps must be a non-empty list")
    ids = []
    for s in steps:
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
            raise ValueError(f"step needs a string id: {s!r}")
        if s.get("gate", "none") not in GATES:
            raise ValueError(f"step '{s['id']}': gate must be one of {GATES}")
        if s.get("voice") not in (None,) + VOICES:
            raise ValueError(f"step '{s['id']}': voice must be one of {VOICES}")
        if s.get("loop") and s.get("gate", "none") == "none":
            raise ValueError(f"step '{s['id']}': a loop needs a gate")
        ids.append(s["id"])
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate step ids")
    for i, st in enumerate(steps if run else []):  # an ungated code step (docs) is seen by the human at a later gate
        if st.get("writes_code") and st.get("gate", "none") == "none" and \
                not any(t.get("gate", "none") != "none" for t in steps[i + 1:]):
            raise ValueError(f"step '{st['id']}' writes code without a gate: it needs a later gated step (pr)")


def load(card_dir):
    with open(os.path.join(card_dir, "state.json")) as f:
        return json.load(f)


def save(card_dir, state):
    with open(os.path.join(card_dir, "state.json"), "w") as f:
        json.dump(state, f, indent=2)


def settings():
    try:
        with open(SETTINGS) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def apply_settings(steps, cfg):
    """auto_advance on: the first gated code step (build, fix) loses its gate; a later gate (pr) must remain."""
    if cfg.get("auto_advance") == "on":
        code = next((s for s in steps if s.get("writes_code") and s.get("gate", "none") != "none"), None)
        if code:
            code.update(gate="none", auto=True)
            validate_steps(steps, run=True)
    return steps


def init(card_dir, steps, workflow=None, settings=None):
    validate_steps(steps, run=True)
    if os.path.basename(os.path.abspath(card_dir)) == "done":
        raise ValueError("card id 'done' is reserved (/approve done); rename the card")
    if os.path.exists(os.path.join(card_dir, "state.json")):
        raise FileExistsError(f"{card_dir} already has a run; resume it instead")
    os.makedirs(os.path.join(card_dir, "worktrees"), exist_ok=True)
    state = {"card": os.path.basename(card_dir.rstrip("/")), "workflow": workflow, "current": steps[0]["id"], "steps": steps}
    if settings:
        state["settings"] = settings  # a snapshot: a later /setup-bureau changes new cards only
    save(card_dir, state)


def _ids(state):
    return [s["id"] for s in state["steps"]]


def _approvals(card_dir):
    try:
        with open(os.path.join(card_dir, "approvals.json")) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _unapprove(card_dir, step_ids):
    a = _approvals(card_dir)
    for i in step_ids:
        a.pop(i, None)
    with open(os.path.join(card_dir, "approvals.json"), "w") as f:
        json.dump(a, f, indent=2)


def _next(state, step_id):
    ids = _ids(state)
    i = ids.index(step_id) + 1
    return ids[i] if i < len(ids) else "done"


def _version(card_dir, name, ext=".md", tag="v"):
    """Move <name>.md to <name>.<tag><N>.md so a redo (or an approved loop round) keeps history."""
    cur = os.path.join(card_dir, name + ext)
    n = 1
    while os.path.exists(os.path.join(card_dir, f"{name}.{tag}{n}{ext}")):
        n += 1
    if os.path.exists(cur):
        os.rename(cur, os.path.join(card_dir, f"{name}.{tag}{n}{ext}"))
    return n


def finish(card_dir):
    s = load(card_dir)
    cur = s["current"]
    if cur == "done" or s.get("awaiting"):
        raise ValueError(f"nothing to finish (current={cur}, awaiting={s.get('awaiting')})")
    step = s["steps"][_ids(s).index(cur)]
    back = _go_back(card_dir, s) if cur == "review" else None
    if back:
        return reject(card_dir, *back)
    if step.get("gate", "none") == "none":
        s["current"] = _next(s, cur)
    else:
        s["awaiting"] = cur
    save(card_dir, s)
    return s


def _severity(card_dir):
    """The value of review.md's first line that is not blank or a heading; a quote of the line further down never counts."""
    try:
        with open(os.path.join(card_dir, "review.md")) as f:
            first = next((l for l in f if l.strip() and not l.lstrip().startswith("#")), "")
    except OSError:
        return None
    m = re.match(r"\W*Highest severity\W*\s*(none|" + "|".join(SEVERITIES) + r")\b", first, re.I)
    return m and m[1].lower()


def _read(path):
    with open(path) as f:
        return f.read()


def _rejects(card_dir):
    return sorted((f for f in os.listdir(card_dir) if re.fullmatch(r"reject-\d+\.md", f)), key=lambda f: int(f[7:-3]))


def _auto_rejects(card_dir):
    return [f for f in _rejects(card_dir) if re.match(r"back to \S+: auto:", _read(os.path.join(card_dir, f)))]


def _go_back_status(card_dir, state):
    """(threshold, review severity, rounds used, round limit, code step) with go_back on, else None (off, or no code step)."""
    cfg = state.get("settings") or {}
    at = cfg.get("go_back")
    code = next((s["id"] for s in state["steps"] if s.get("writes_code")), None)  # peer-review has none
    if at not in SEVERITIES or not code:
        return None
    return at, _severity(card_dir), len(_auto_rejects(card_dir)), int(cfg.get("go_back_rounds", 4)), code


def _go_back(card_dir, state):
    """(code step, reason) when the human's go_back setting sends a finished review back on its own, else None."""
    st = _go_back_status(card_dir, state)
    if not st:
        return None
    at, sev, used, rounds, code = st
    if sev not in SEVERITIES or SEVERITIES.index(sev) < SEVERITIES.index(at) or used >= rounds:
        return None
    return code, f"auto: review found {sev} (round {used + 1} of {rounds})"


def _auto_rows(card_dir, state, step):
    """At the review and pr gates: with go_back on, rounds used of the limit and why it stopped; else past auto go-backs."""
    auto = _auto_rejects(card_dir)
    files = f" ({', '.join(auto)})" if auto else ""
    st = step in ("review", "pr") and _go_back_status(card_dir, state)  # other gates: no loop to report
    if not st:
        return _row("Auto:", f"{len(auto)} go-back{'s' if len(auto) > 1 else ''} from review{files}") if auto else ""
    at, sev, used, rounds, _ = st
    reason = ("review.md has no `Highest severity:` line" if not sev else "clean review" if sev == "none"
              else f"below {at}" if SEVERITIES.index(sev) < SEVERITIES.index(at)
              else "limit reached" if used >= rounds else f"review found {sev}")
    return _row("Auto:", f"{used} of {rounds} go-back rounds; stopped: {reason}{files}")


def _last_auto(card_dir, step):
    """The Auto row right after an automatic go-back: while the newest reject-N.md is an auto one back to <step>."""
    rejects = _rejects(card_dir)
    m = rejects and re.match(r"back to " + re.escape(step) + r": auto: (.*)", _read(os.path.join(card_dir, rejects[-1])))
    return _row("Auto:", f"go-back, {m[1].strip()}") if m else ""


SIDE_EFFECTS = {"pr": "pushes the branch and opens a draft PR, then ",
                "reply": "pushes the branch (if any) and posts reply.json, then ",
                "review-comments": "posts the review in review-comments.json, then "}  # what approve.py runs before advancing


def _row(label, text):
    return f"  {label:<11}{text}\n"


def _where(cid, state):
    """The Card and Steps rows: where the card stands, readable without the conversation. A step is [x] once it is behind `current`."""
    ids, cur = _ids(state), state["current"]
    pos = f"done ({len(ids)} steps)" if cur == "done" else f"step {ids.index(cur) + 1} of {len(ids)}"
    done = len(ids) if cur == "done" else ids.index(cur)
    boxes = " -> ".join(f"[{'x' if i < done else ' '}] {sid}" for i, sid in enumerate(ids))
    return _row("Card:", f"{cid} · {state.get('workflow') or '?'} · {pos}") + _row("Steps:", boxes)


def _questions(card_dir, step_id):
    """Short labels of the artifact's `## Open questions`: each item's `Label:` prefix, else the whole item."""
    try:
        with open(os.path.join(card_dir, step_id + ".md")) as f:
            text = f.read()
    except OSError:
        return []
    m = re.search(r"^## Open questions[ \t]*\n(.*?)(?=^## |\Z)", text, re.S | re.M | re.I)
    body = m.group(1).strip() if m else ""
    if re.match(r"\s*(?:[-*]|\d+[.)])?[ \t]*\**(?:none|n/a)\**[ \t]*(?:$|[.(:—-])", body, re.I | re.M) and "?" not in body.split("\n")[0]:
        return []
    items = re.split(r"^(?:[-*]|\d+[.)])\s+", body, flags=re.M)
    if items[0].strip().endswith(":"):
        items = items[1:]  # a lead-in such as "Two things:" is not a question
    return [_label(" ".join(i.split())) for i in items if i.strip()]


def _label(item):
    """The short form of one question: its `Label:` (or `**Label:**`) prefix when it has a short one without a '?', else the whole item."""
    m = re.match(r"([^:?]{1,40}):\**(?:\s|$)", item)
    return m.group(1).strip("* ") if m else item


def _starts(state, step_id):
    nxt = _next(state, step_id)
    if nxt == "done":
        return "the run ends"
    s = state["steps"][_ids(state).index(nxt)]
    voice = f"voice {s['voice']}, " if s.get("voice") else ""
    return f"{nxt} starts ({s.get('persona', '-')}, {voice}gate {s.get('gate', 'none')})"


def next_block(card_dir, state):
    """The human-facing Next block for the state a transition (`finish`, `advance`, `revise`, `reject`) just left; a parent card adds its children."""
    block = _block(card_dir, state)
    if os.path.exists(os.path.join(card_dir, "tasks.md")):
        import project  # lazy: project imports desk
        try:
            block += "\n  Children:\n" + project.table(card_dir)
        except (ValueError, OSError) as e:
            block += f"\n  Children:  unreadable ({e})"
    return block


def _block(card_dir, state):
    aw, cur = state.get("awaiting"), state["current"]
    # the folder is the id everywhere (/approve, branches); state["card"] goes stale if it is renamed
    cid = os.path.basename(os.path.abspath(card_dir))
    where = _where(cid, state)
    if aw:
        loop = state["steps"][_ids(state).index(aw)].get("loop")
        after = SIDE_EFFECTS.get(aw, "") + _starts(state, aw)
        qs = _questions(card_dir, aw)
        return ("Next\n" + where
                + _row("Review:", os.path.join(card_dir, aw + ".md"))
                + _auto_rows(card_dir, state, aw)
                + "".join(_row("Questions:" if i == 0 else "", f"- {q}") for i, q in enumerate(qs))
                + ("" if qs else _row("Questions:", "none"))
                + _row("Approve:", f"/approve {cid} -> " + (f"another round of {aw}" if loop else after))
                + (_row("Finish:", f"/approve {cid} done -> ends the loop; {after}") if loop else "")
                + _row("Feedback:", f"reply -> redoes {aw}")
                + _row("Go back:", '"go back to <step>" -> reopens an earlier step')).rstrip("\n")
    if cur == "done":
        ids = _ids(state)
        needed = "merge the draft PR (yours)" if "pr" in ids else "nothing; the PR's author merges" if {"reply", "review-comments"} & set(ids) else "nothing"
        return f"Next\n{where}{_row('Run:', 'none')}{_row('Needed:', needed)}".rstrip("\n")
    looping = cur in _ids(state) and state["steps"][_ids(state).index(cur)].get("loop")
    finish_row = _row("Finish:", f"/approve {cid} done -> ends the loop") if looping else ""
    return (f"Next\n{where}{_row('Run:', f'none (continuing with {cur})')}{_last_auto(card_dir, cur)}"
            f"{_previous(card_dir, cur)}{finish_row}").rstrip("\n")


def _previous(card_dir, step):
    """A row naming the copy revise or a loop round moved <step>.md to, while no new <step>.md exists."""
    if os.path.exists(os.path.join(card_dir, step + ".md")):
        return ""
    kept = [f for f in os.listdir(card_dir) if re.fullmatch(re.escape(step) + r"\.(?:v|round-)\d+\.md", f)]
    if not kept:
        return ""
    last = max(kept, key=lambda f: os.path.getmtime(os.path.join(card_dir, f)))
    return _row("Previous:", f"{last} (kept); write a new {step}.md")


def advance(card_dir):
    s = load(card_dir)
    aw = s.get("awaiting")
    if not aw:  # `/approve <card> done` between rounds records `done` for the current loop step
        cur = s["current"]
        if cur in _ids(s) and _approvals(card_dir).get(cur) == "done" and s["steps"][_ids(s).index(cur)].get("loop"):
            aw = cur
    if not aw:
        raise ValueError("no step is awaiting approval")
    approved = _approvals(card_dir).get(aw)
    if not approved:
        raise ValueError(f"step '{aw}' is not approved; the human must run /approve")
    s["awaiting"] = None
    if s["steps"][_ids(s).index(aw)].get("loop") and approved != "done":
        _version(card_dir, aw, tag="round-")  # round approved: keep it, stay for the next one
        _unapprove(card_dir, [aw])  # the next round needs its own /approve
        s["current"] = aw
    else:
        s["current"] = _next(s, aw)
    save(card_dir, s)
    return s


def revise(card_dir, feedback):
    s = load(card_dir)
    step = s.get("awaiting") or s["current"]
    n = _version(card_dir, step)
    with open(os.path.join(card_dir, f"{step}.feedback-{n}.md"), "w") as f:
        f.write(feedback + "\n")
    _unapprove(card_dir, [step])
    s["awaiting"], s["current"] = None, step
    save(card_dir, s)
    return s


def reject(card_dir, to_step, reason):
    s = load(card_dir)
    ids = _ids(s)
    if to_step not in ids:
        raise ValueError(f"unknown step '{to_step}'")
    n = 1
    while os.path.exists(os.path.join(card_dir, f"reject-{n}.md")):
        n += 1
    with open(os.path.join(card_dir, f"reject-{n}.md"), "w") as f:
        f.write(f"back to {to_step}: {reason}\n")
    _unapprove(card_dir, ids[ids.index(to_step):])
    s["awaiting"], s["current"] = None, to_step
    save(card_dir, s)
    return s


def add(card_dir, after_id, step):
    s = load(card_dir)
    ids = _ids(s)
    if after_id not in ids:
        raise ValueError(f"unknown step '{after_id}'")
    steps = s["steps"][: ids.index(after_id) + 1] + [step] + s["steps"][ids.index(after_id) + 1:]
    validate_steps(steps, run=True)
    s["steps"] = steps
    save(card_dir, s)
    return s


def skip(card_dir, step_id):
    s = load(card_dir)
    ids = _ids(s)
    if step_id not in ids or ids.index(step_id) <= (ids.index(s["current"]) if s["current"] in ids else len(ids)):
        raise ValueError("only steps after the current one can be skipped")
    s["steps"] = [x for x in s["steps"] if x["id"] != step_id]
    validate_steps(s["steps"], run=True)
    save(card_dir, s)
    return s


def _cards(desk_dir):
    """Every run's card dir, nested tasks included, skipping desk/.archive and worktrees."""
    for root, dirs, files in os.walk(desk_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]  # desk/.archive
        if "state.json" in files and "worktrees" not in os.path.relpath(root, desk_dir).split(os.sep):
            yield root


def list_cards(desk_dir):
    """One line per run, nested tasks included: path, workflow, current step, awaiting."""
    rows = []
    for root in _cards(desk_dir):
        s = load(root)
        rows.append(f"{os.path.relpath(root, desk_dir)}\t{s.get('workflow')}\t{s['current']}\t{s.get('awaiting') or '-'}")
    return rows


def _git(path, *args):
    return subprocess.run(["git", "-C", path, *args], capture_output=True, text=True)


def _linked(wt):
    """The worktree opens as its own checkout (a broken .git link fails; a missing one would find a parent repo)."""
    r = _git(wt, "rev-parse", "--show-toplevel")
    return r.returncode == 0 and os.path.realpath(r.stdout.strip()) == os.path.realpath(wt)


def doctor(card_dir, repos):
    """One card's problems, one line each with its fix; `fixed: ...` lines are repairs already made.
    The only write is git's own worktree repair; card state, approvals and the claim log are never touched."""
    card_dir = os.path.abspath(card_dir)
    name = os.path.basename(card_dir)
    if not os.path.isdir(card_dir):
        return [f"not a card folder ({card_dir}). Fix: pass desk/<card>, or no argument for every card"]
    try:
        s = load(card_dir)
        ids, cur, aw = _ids(s), s.get("current"), s.get("awaiting")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        return [f"state.json unreadable ({type(e).__name__}: {e}). Fix: restore it, or archive the card"]
    out = []
    if not s.get("parent") and not os.path.exists(os.path.join(card_dir, "sessions.jsonl")):  # a child runs under its parent's session
        out.append(f"no claim log. Fix: /work {name}")
    if s.get("card") != name:
        out.append(f"state.json names card '{s.get('card')}', so the folder was renamed (the claim log and worktrees "
                   f"are bound to the old path). Fix: move it back to desk/{s.get('card')}")
    if cur != "done" and cur not in ids:
        out.append(f"current '{cur}' is not a step. Fix: python3 scripts/desk.py reject {card_dir} <step> '<reason>'")
    if aw and aw not in ids:
        out.append(f"awaiting '{aw}' is not a step. Fix: python3 scripts/desk.py reject {card_dir} <step> '<reason>'")
    reached = ids[:ids.index(cur) + 1] if cur in ids else ids
    try:
        approved = _approvals(card_dir)
    except (OSError, ValueError) as e:  # a folder, or not UTF-8
        out.append(f"approvals.json is not readable ({type(e).__name__}). Fix: the human repairs it")
        approved = {}
    if not isinstance(approved, dict):
        out.append("approvals.json is not an object, so desk.py advance cannot read it. Fix: the human repairs it")
        approved = {}
    for step in approved:
        if step not in reached:
            out.append(f"approvals.json approves '{step}', a step the card has not reached. "
                       f"Fix: the human removes it from approvals.json")
    if cur == "done":
        pr = os.path.join(card_dir, "pr.md")
        if os.path.exists(pr):
            with open(pr) as f:
                if not re.search(r"^## Opened$", f.read(), re.M):
                    out.append(f"done, but the PR was never opened. Fix: python3 scripts/pr.py {card_dir}")
        try:
            with open(os.path.join(card_dir, "reply.json")) as f:
                replies = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            replies = []
        left = [r for r in replies if isinstance(r, dict) and not r.get("posted")] if isinstance(replies, list) else []
        if left:
            out.append(f"done, but {len(left)} of {len(replies)} replies were never posted. "
                       f"Fix: python3 scripts/reply.py {card_dir}")
        try:
            with open(os.path.join(card_dir, "review-comments.json")) as f:
                draft = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            draft = None
        if isinstance(draft, dict) and not draft.get("posted"):
            out.append(f"done, but the review in review-comments.json was never posted. Fix: python3 scripts/post_review.py {card_dir}")
    root = os.path.join(card_dir, "worktrees")
    for repo in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        wt = os.path.join(root, repo)
        if not os.path.isdir(wt):  # stray files (.DS_Store); worktree.py only makes dirs here
            continue
        if not os.path.exists(os.path.join(wt, ".git")):  # without it, git would answer for a parent repo
            out.append(f"worktree {repo} is not a git worktree (no .git). "
                       f"Fix: remove {wt}, then python3 scripts/worktree.py {card_dir} {repo}")
            continue
        if not _linked(wt):
            clone = repos.get(repo, {}).get("path")
            if not clone or not os.path.isdir(clone):
                out.append(f"worktree {repo} is broken and repos.yaml has no existing path for '{repo}' ({clone}). "
                           f"Fix: correct repos.yaml, then run doctor again")
                continue
            r = _git(clone, "worktree", "repair", wt)
            if not _linked(wt):
                out.append(f"worktree {repo} is broken and git worktree repair failed: {r.stderr.strip()}")
                continue
            out.append(f"fixed: worktree {repo} relinked to {clone}")
        branch = _git(wt, "branch", "--show-current").stdout.strip()
        if "pr" in ids and branch != f"bureau/{name}":  # pr.py pushes bureau/<card> (pr-review cards have no pr step)
            out.append(f"worktree {repo} is on '{branch}', not bureau/{name}, the branch pr.py pushes. "
                       f"Fix: git -C {wt} branch -m bureau/{name}")
    return out


def sweep(desk_dir, card, repos):
    """(card, line) for one card or every active card; a crash inside doctor() is one line, not the end of the run."""
    found = []
    for c in [card] if card else _cards(desk_dir):
        try:
            lines = doctor(c, repos)
        except Exception as e:  # state.json and approvals errors are reported inside doctor; this is for its bugs
            lines = [f"could not check this card ({type(e).__name__}: {e}). Fix: report it as a doctor bug"]
        found += [(os.path.relpath(os.path.abspath(c), desk_dir), x) for x in lines]
    return found


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"]:
        print("\n".join(list_cards(a[1] if len(a) > 1 else os.path.join(worktree.BUREAU, "desk"))))
        sys.exit(0)
    if a[:1] == ["doctor"]:
        try:
            repos = worktree.read_repos(os.environ.get("BUREAU_REPOS", os.path.join(worktree.BUREAU, "repos.yaml")))
        except (OSError, ValueError):
            repos = {}  # every broken worktree then reports repos.yaml
        found = sweep(os.environ.get("BUREAU_DESK") or os.path.join(worktree.BUREAU, "desk"), a[1] if len(a) > 1 else None, repos)
        print("\n".join(f"{c}: {x}" for c, x in found) or "all cards healthy")
        sys.exit(1 if any(not x.startswith("fixed:") for _, x in found) else 0)
    try:
        cmd = {"init": lambda: init(a[1], json.loads(a[2])), "finish": lambda: finish(a[1]),
               "advance": lambda: advance(a[1]), "revise": lambda: revise(a[1], a[2]),
               "reject": lambda: reject(a[1], a[2], a[3]), "add": lambda: add(a[1], a[2], json.loads(a[3])),
               "skip": lambda: skip(a[1], a[2]), "next": lambda: load(a[1])}[a[0]]
    except (IndexError, KeyError):
        sys.exit(__doc__)
    try:
        out = cmd()
        if a[0] in ("finish", "advance", "next", "revise", "reject"):
            print(next_block(a[1], out))
    except ValueError as e:
        sys.exit(f"error: {e}")
