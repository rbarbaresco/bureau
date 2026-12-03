#!/usr/bin/env python3
"""Push the PR branch and post the replies for a card whose `reply` step the human approved.

Usage: reply.py <card-dir>
Pushes the card's commits to the PR's head branch (never force): the PR of the worktree's branch, or the first
github.com/<owner>/<repo>/pull/<n> link in card.md when the branch is on no PR of its own. Then posts each entry
of desk/<card>/reply.json. With no worktree (no code changed) it skips the push and posts to that link. reply.json:
[{"in_reply_to": <review comment id or null>, "body": "..."}]. An id replies in that review thread;
null adds a PR comment. Posted entries are marked in reply.json, so a re-run skips them.
Never resolves threads (the reviewer does). Exits non-zero on any failure; safe to run again.
"""
import json
import os
import re
import sys

from pr import load, run


def card_link(card):
    """The first PR link in card.md; intake writes the card's own Source line first."""
    try:
        with open(os.path.join(card, "card.md")) as f:
            return re.search(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)", f.read())
    except FileNotFoundError:
        return None


def post_replies(card):
    card = os.path.abspath(card)
    state = load(os.path.join(card, "state.json"))
    ids = [s["id"] for s in state.get("steps", [])]
    # a done card is allowed too, like pr.py: it repairs a push or post that failed after the card moved on
    if not (state.get("awaiting") == "reply" or (state.get("current") == "done" and "reply" in ids)):
        sys.exit(f"{card}: step 'reply' is not awaiting (awaiting={state.get('awaiting')}); nothing to post.")
    if not load(os.path.join(card, "approvals.json")).get("reply"):
        sys.exit("step 'reply' is not approved; the human must run /approve.")
    root = os.path.join(card, "worktrees")
    trees = sorted(d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))) if os.path.isdir(root) else []
    if len(trees) > 1:  # shortcut: one worktree per card
        sys.exit(f"expected at most one worktree under {card}/worktrees, found {len(trees)}.")
    wt = os.path.join(root, trees[0]) if trees else None
    if not wt:  # no code changed (fix skipped): nothing to push, the PR comes from the card's source link
        link = card_link(card)
        if not link:
            sys.exit(f"no worktree and no github.com/<owner>/<repo>/pull/<n> link in {card}/card.md: "
                     "add the PR link to card.md.")
    path = os.path.join(card, "reply.json")
    try:
        with open(path) as f:
            replies = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError) as e:
        sys.exit(f"{path} missing or invalid ({e}): write the replies first.")
    # validate everything before the push, so bad input cannot leave some replies posted and others not
    if not isinstance(replies, list) or not all(
            isinstance(r, dict) and isinstance(r.get("body"), str) and r["body"].strip() for r in replies):
        sys.exit(f"{path} must be a list of objects, each with a non-empty string 'body'.")
    if wt:
        if run(["git", "-C", wt, "status", "--porcelain"]):
            sys.exit(f"uncommitted changes in {wt}: commit them first.")
        repo = run(["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"], cwd=wt)
        branch = run(["git", "-C", wt, "symbolic-ref", "-q", "--short", "HEAD"])
        try:  # the PR of the worktree's branch, retried like every other call
            pr = json.loads(run(["gh", "pr", "view", branch, "--json", "number,headRefName,isCrossRepository"], cwd=wt))
        except SystemExit as e:  # else the PR linked in card.md: the card's commits land on an existing PR's branch
            link = card_link(card)
            if not link:
                sys.exit(f"{e} No github.com/<owner>/<repo>/pull/<n> link in {card}/card.md either: "
                         "add the PR link to card.md.")
            repo, number = link.groups()
            pr = json.loads(run(["gh", "pr", "view", number, "--repo", repo,
                                 "--json", "headRefName,isCrossRepository"], cwd=wt))
        else:
            number = str(pr["number"])
        if pr["isCrossRepository"]:  # a fork's head branch exists on no origin: push the branch's upstream, as before
            run(["git", "-C", wt, "push"])
        else:  # the card's commits belong on the PR's head branch, upstream or not
            run(["git", "-C", wt, "push", "origin", f"HEAD:{pr['headRefName']}"])
    else:
        repo, number = link.groups()
    posted = 0
    for r in replies:
        if r.get("posted"):
            continue
        if r.get("in_reply_to"):
            run(["gh", "api", f"repos/{repo}/pulls/{number}/comments/{r['in_reply_to']}/replies",
                 "-f", f"body={r['body']}"], creates=True, cwd=wt)
        else:
            run(["gh", "pr", "comment", number, "--repo", repo, "--body-file", "-"], creates=True, cwd=wt, input=r["body"])
        r["posted"] = True
        posted += 1
        with open(path, "w") as f:  # after each post, so a failure half-way does not repeat the earlier ones
            json.dump(replies, f, indent=2)
    return f"{'pushed; ' if wt else ''}{posted} replies posted on PR #{number}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(post_replies(sys.argv[1]))
