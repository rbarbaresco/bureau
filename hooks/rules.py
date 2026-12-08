#!/usr/bin/env python3
"""Resolve and acknowledge the instruction files that apply to a card's repo.

Usage: rules.py <desk/.../worktrees/<repo>>
       rules.py <desk/<card-id>> <repo>    # before the worktree exists: rules from the registered clone
Prints every applicable rule file, then records a digest in <card>/ack.json.
gate.py denies code writes in the worktree until that digest is current.
"""
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import worktree

BUREAU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WT = re.compile(r"^(?P<card>.*?/desk/.+?)/worktrees/(?P<repo>[^/]+)(?:/|$)")
NAMES = ("AGENTS.md", "CLAUDE.md")
IMPORT = re.compile(r"(?:^|\s)@([~/.\w-][^\s]*)")


def clone_of(wt):
    """Original clone of a worktree: its ancestors hold rules the worktree's path loses."""
    git = os.path.join(wt, ".git")
    if os.path.isdir(git):
        return wt
    with open(git) as f:
        gitdir = f.read().split("gitdir:", 1)[1].strip()
    return gitdir.split("/.git/worktrees/")[0]


def _imports(path, seen, depth=0):
    if path in seen or depth > 5 or not os.path.isfile(path):
        return
    seen.append(path)
    with open(path, errors="replace") as f:
        text = f.read()
    for ref in IMPORT.findall(text):
        target = os.path.normpath(os.path.join(os.path.dirname(path), os.path.expanduser(ref)))
        _imports(target, seen, depth + 1)


def collect(wt):
    clone = os.path.realpath(clone_of(wt))
    dirs = []
    d = os.path.dirname(clone)
    while True:
        dirs.append(d)
        if d == "/":
            break
        d = os.path.dirname(d)
    # outermost first: Bureau base, clone ancestors, then the worktree's own files (branch-specific)
    roots = [BUREAU] + dirs[::-1] + [os.path.realpath(wt)]
    seen = []
    for root in roots:
        for name in NAMES:
            _imports(os.path.join(root, name), seen)
    return seen


def digest(wt):
    h = hashlib.sha256()
    for path in collect(wt):
        with open(path, "rb") as f:
            h.update(path.encode() + b"\0" + f.read() + b"\0")
    return h.hexdigest()


def target_of(card, repo):
    """Where a repo's rules live for this card: its worktree if it exists, else the registered clone."""
    wt = os.path.join(card, "worktrees", repo)
    if os.path.isdir(wt):
        return wt
    try:
        repos = worktree.read_repos(os.environ.get("BUREAU_REPOS", os.path.join(BUREAU, "repos.yaml")))
    except FileNotFoundError as e:
        sys.exit(str(e))
    if repo not in repos:
        sys.exit(f"unknown repo '{repo}'; known: {', '.join(repos) or 'none'}")
    clone = repos[repo].get("path")
    if not clone or not os.path.isdir(clone):
        sys.exit(f"repo '{repo}' has no clone at {clone or 'an unset path'}; fix repos.yaml")
    return clone


def main(argv):
    if len(argv) == 1:
        target = os.path.abspath(argv[0])
        m = WT.match(target + "/")
        if not m:
            sys.exit(f"not a desk worktree: {argv[0]}")
        card, repo = m["card"], m["repo"]
    else:
        card = os.path.abspath(argv[0])
        if not os.path.isdir(card):
            sys.exit(f"no card folder: {card}")
        repo = argv[1]
        target = target_of(card, repo)
    files = collect(target)
    for path in files:
        with open(path, errors="replace") as f:
            print(f"===== {path} =====\n{f.read()}\n")
    ack_path = os.path.join(card, "ack.json")
    try:
        with open(ack_path) as f:
            ack = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        ack = {}
    ack[repo] = digest(target)
    with open(ack_path, "w") as f:
        json.dump(ack, f, indent=2)
    print(f"===== {len(files)} rule files loaded; ack recorded for {repo} =====")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(sys.argv[1:])
