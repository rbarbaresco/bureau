#!/usr/bin/env python3
"""Move a finished card out of desk/ into desk/.archive/ and remove its worktrees.

Usage: archive.py <card-dir> [--force]
Refuses, moving nothing, unless the card is directly under desk/, `done` (a parent card: every child card done too, their worktrees removed with it) or closed before its workflow
started (no `state.json`; a corrupt one is refused), not held by another live session, not already archived, and every worktree is clean with its branch pushed. Local branches are kept.
A dirty or unpushed worktree is refused with a list of what would be lost; --force archives anyway
(uncommitted changes are discarded, unpushed commits stay on the local branch). The caller confirms with the human first.
Ignored files in a worktree (a local .env) are deleted with it. Worktrees go first, so a failure
partway can leave the card on the desk with some worktrees already removed; running it again finishes the job.
Archive dir: $BUREAU_ARCHIVE, else desk/.archive/ (scripts/ui.py reads the same). The dot keeps it out of the desk scans.
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
import sessions  # noqa: E402


def git(wt, *args):
    return subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True)


def archive(card, desk=sessions.DESK, force=False):
    card = os.path.realpath(card)
    cid = os.path.basename(card)
    if os.path.dirname(card) != os.path.realpath(desk) or not re.fullmatch(r"[\w.-]+", cid):
        sys.exit(f"{card}: not a card directly under {desk}.")
    try:
        with open(os.path.join(card, "state.json")) as f:
            current = json.load(f).get("current")
    except FileNotFoundError:  # closed before its workflow started: no step to be done at
        current = "done"
    except json.JSONDecodeError:
        sys.exit(f"{cid}: no readable state.json; only a done card can be archived.")
    if current != "done":
        sys.exit(f"{cid} is at step '{current}', not done; only a done card can be archived.")
    dest = os.path.join(os.environ.get("BUREAU_ARCHIVE") or os.path.join(desk, ".archive"), cid)
    if os.path.exists(dest):
        sys.exit(f"{dest} already exists.")
    e = sessions.last(card)
    if e and sessions.status(card, None) == "held" and e["pid"] != sessions.my_pid():  # my own claim is not a holder
        sys.exit(f"{cid} is held by live session {e['session']} (pid {e['pid']}); close it first.")
    # a parent card (scripts/project.py) holds child cards: all must be done, and their worktrees go too
    kids = sorted(d for d in os.listdir(card) if d != "worktrees" and os.path.isfile(os.path.join(card, d, "state.json")))
    open_kids = []
    for k in kids:
        try:
            with open(os.path.join(card, k, "state.json")) as f:
                if json.load(f).get("current") != "done":
                    open_kids.append(k)
        except (OSError, json.JSONDecodeError):
            open_kids.append(k)
    if open_kids:
        sys.exit(f"{cid} has child cards that are not done: {', '.join(open_kids)}; only a finished project can be archived.")
    roots = [os.path.join(c, "worktrees") for c in [card] + [os.path.join(card, k) for k in kids]]
    trees = sorted(os.path.join(r, d) for r in roots if os.path.isdir(r) for d in os.listdir(r))
    lost = []
    for wt in trees:
        if os.path.realpath(git(wt, "rev-parse", "--show-toplevel").stdout.strip()) != os.path.realpath(wt):
            sys.exit(f"{wt} is not a git worktree.")
        if git(wt, "status", "--porcelain").stdout.strip():
            lost.append(f"{wt}: uncommitted changes would be discarded")
        ahead = git(wt, "rev-list", "--count", "@{u}..HEAD")
        if ahead.returncode or ahead.stdout.strip() != "0":
            lost.append(f"{wt}: branch is not fully pushed (no upstream, or commits ahead of it); the commits stay on the local branch")
    if lost and not force:
        sys.exit("\n".join(lost) + "\nPush or commit first, or re-run with --force to archive anyway.")
    for wt in trees:
        common = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()
        r = subprocess.run(["git", "-C", os.path.dirname(common), "worktree", "remove", *(["--force"] if force else []), wt], capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"git worktree remove {wt} failed: {r.stderr.strip()}")
    for root in roots:
        try:
            os.rmdir(root)
        except OSError:  # stray files, or no worktrees dir at all: they move with the card
            pass
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(card, dest)
    return dest


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--force"]
    if len(args) != 1:
        sys.exit(__doc__)
    print(archive(args[0], force="--force" in sys.argv))
