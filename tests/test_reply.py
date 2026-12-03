import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPLY = os.path.join(ROOT, "scripts", "reply.py")
WORKTREE = os.path.join(ROOT, "scripts", "worktree.py")
STEPS = [{"id": "fix", "gate": "approve", "writes_code": True}, {"id": "reply", "gate": "approve"}]
# stand-in for `gh`: answers the two lookups, logs every other call (args, then stdin) to $T/calls;
# `pr comment` first fails $FAILS times with $ERR on stderr, counting every call in $T/n
FAKE_GH = """#!/bin/sh
case "$1 $2" in
  "pr view") case "$3" in bureau/*) echo "no pull requests found for branch $3" >&2; exit 1 ;; esac
     echo '{"number": 7, "headRefName": "feat/x", "isCrossRepository": false}' ;;
  "repo view") echo o/r ;;
  "pr comment") n=$(cat "$T/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$T/n"
     if [ "$n" -lt "${FAILS:-0}" ]; then echo "$ERR" >&2; exit 1; fi
     echo "$@" >> "$T/calls"; cat >> "$T/calls" ;;
  *) case "$*" in *FAIL*) [ -f "$T/ok" ] || exit 1 ;; esac
     echo "$@" >> "$T/calls"; [ "$1 $2" = "pr comment" ] && cat >> "$T/calls" ;;
esac
exit 0
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def git(path, *args):
    return subprocess.run(["git", "-C", path, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


class ReplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.origin, self.clone = os.path.join(self.tmp, "origin.git"), os.path.join(self.tmp, "clone")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.clone], check=True)
        git(self.clone, "remote", "add", "origin", self.origin)
        git(self.clone, "commit", "-q", "--allow-empty", "-m", "init")
        git(self.clone, "push", "-q", "origin", "main:feat/x")
        repos = os.path.join(self.tmp, "repos.yaml")
        write(repos, f"repos:\n  clone:\n    path: {self.clone}\n    base: main\n")
        self.card = os.path.join(self.tmp, "desk", "pr-7")
        write(os.path.join(self.card, "state.json"),
              json.dumps({"card": "pr-7", "current": "reply", "awaiting": "reply", "steps": STEPS}))
        self.wt = subprocess.run([sys.executable, WORKTREE, self.card, "clone", "--repos", repos, "--branch", "feat/x"],
                                 check=True, capture_output=True, text=True).stdout.splitlines()[-1]
        write(os.path.join(self.wt, "app.py"), "x\n")
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-qm", "fix")
        self.approve(reply=True)
        write(os.path.join(self.card, "reply.json"), json.dumps(
            [{"in_reply_to": 11, "body": "Fixed in abc"}, {"in_reply_to": None, "body": "Thanks all"}]))
        self.bin = os.path.join(self.tmp, "bin")
        write(os.path.join(self.bin, "gh"), FAKE_GH)
        os.chmod(os.path.join(self.bin, "gh"), 0o755)

    def approve(self, **a):
        write(os.path.join(self.card, "approvals.json"), json.dumps(a))

    def run_reply(self, **extra):
        env = {**os.environ, "PATH": self.bin + os.pathsep + os.environ["PATH"], "T": self.tmp, **extra}
        return subprocess.run([sys.executable, REPLY, self.card], env=env, capture_output=True, text=True)

    def calls(self):
        try:
            with open(os.path.join(self.tmp, "calls")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def test_pushes_and_posts_inline_and_top_level(self):
        r = self.run_reply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("fix", git(self.origin, "log", "--format=%s", "feat/x"))
        self.assertIn("api repos/o/r/pulls/7/comments/11/replies -f body=Fixed in abc", self.calls())
        self.assertIn("pr comment 7 --repo o/r --body-file -\nThanks all", self.calls())
        self.assertNotIn("resolve", self.calls())

    def test_pushes_the_card_branch_to_the_pr_head_branch(self):
        # a card working on an existing PR: the worktree sits on the card's own branch, the PR linked in card.md
        self.card = os.path.join(self.tmp, "desk", "bureau-42")
        write(os.path.join(self.card, "state.json"),
              json.dumps({"card": "bureau-42", "current": "reply", "awaiting": "reply", "steps": STEPS}))
        write(os.path.join(self.card, "card.md"), "# t\n\nSource: https://github.com/o/r/pull/7\n")
        self.approve(reply=True)
        write(os.path.join(self.card, "reply.json"), json.dumps([{"in_reply_to": None, "body": "Ship it"}]))
        wt = subprocess.run([sys.executable, WORKTREE, self.card, "clone", "--repos", os.path.join(self.tmp, "repos.yaml")],
                            check=True, capture_output=True, text=True).stdout.splitlines()[-1]
        write(os.path.join(wt, "onto.py"), "x\n")
        git(wt, "add", "-A")
        git(wt, "commit", "-qm", "onto pr")
        r = self.run_reply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("onto pr", git(self.origin, "log", "--format=%s", "feat/x"))  # the head branch got the commit
        self.assertIn("pr comment 7 --repo o/r --body-file -\nShip it", self.calls())

    def test_refused_push_shows_the_full_stderr(self):
        # a refused push (a pre-push hook) reports every line of stderr, not just git's last one
        bin2 = os.path.join(self.tmp, "bin2")
        write(os.path.join(bin2, "git"), f"""#!/bin/sh
case "$*" in *" push"*)
  echo "remote: pre-push hook: make sync" >&2
  echo "error: failed to push some refs to 'origin'" >&2
  exit 1 ;;
esac
exec {shutil.which("git")} "$@"
""")
        os.chmod(os.path.join(bin2, "git"), 0o755)
        r = self.run_reply(PATH=bin2 + os.pathsep + self.bin + os.pathsep + os.environ["PATH"])
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pre-push hook: make sync", r.stderr)
        self.assertIn("failed to push some refs", r.stderr)
        self.assertEqual(self.calls(), "")

    def test_rerun_skips_posted_replies(self):
        self.run_reply()
        self.run_reply()
        self.assertEqual(self.calls().count("Fixed in abc"), 1)

    def test_post_is_retried_only_when_the_request_was_never_sent(self):
        r = self.run_reply(FAILS="1", ERR='Post "https://api.github.com/graphql": dial tcp 1.2.3.4:443: i/o timeout')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.calls().count("Thanks all"), 1)
        os.remove(os.path.join(self.tmp, "n"))
        write(os.path.join(self.card, "reply.json"), json.dumps([{"in_reply_to": None, "body": "Again"}]))
        r = self.run_reply(FAILS="1", ERR="read tcp 1.2.3.4:443: connection reset by peer")
        self.assertNotEqual(r.returncode, 0)  # the comment may already be posted: a retry could post it twice
        with open(os.path.join(self.tmp, "n")) as f:
            self.assertEqual(f.read().strip(), "1")

    def test_refused_cases(self):
        self.approve()
        self.assertIn("not approved", self.run_reply().stderr)
        self.approve(reply=True)
        write(os.path.join(self.wt, "dirty.py"), "x\n")
        self.assertIn("uncommitted", self.run_reply().stderr)
        os.remove(os.path.join(self.wt, "dirty.py"))
        os.remove(os.path.join(self.card, "reply.json"))
        self.assertIn("reply.json", self.run_reply().stderr)
        write(os.path.join(self.card, "state.json"),
              json.dumps({"card": "pr-7", "current": "fix", "awaiting": "fix", "steps": STEPS}))
        self.assertIn("not awaiting", self.run_reply().stderr)
        self.assertEqual(self.calls(), "")

    def test_bad_reply_json_is_rejected_before_anything_runs(self):
        for bad in ('{"a": 1}', '[1]', '[{"in_reply_to": 1}]', '[{"body": "  "}]',
                    '[{"in_reply_to": 11, "body": "ok"}, {"in_reply_to": 12}]'):
            write(os.path.join(self.card, "reply.json"), bad)
            self.assertIn("non-empty string 'body'", self.run_reply().stderr, bad)
        self.assertEqual(self.calls(), "")
        self.assertEqual(git(self.origin, "log", "--format=%s", "feat/x").count("fix"), 0)

    def test_failure_midway_then_rerun_posts_only_the_rest(self):
        write(os.path.join(self.card, "reply.json"), json.dumps(
            [{"in_reply_to": 11, "body": "first"}, {"in_reply_to": 12, "body": "FAIL second"}]))
        self.assertNotEqual(self.run_reply().returncode, 0)
        write(os.path.join(self.tmp, "ok"), "")
        r = self.run_reply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 replies posted", r.stdout)
        self.assertEqual(self.calls().count("first"), 1)
        self.assertEqual(self.calls().count("FAIL second"), 1)

    def test_diverged_remote_is_not_overwritten(self):
        other = os.path.join(self.tmp, "other")
        subprocess.run(["git", "clone", "-q", "-b", "feat/x", self.origin, other], check=True)
        write(os.path.join(other, "theirs.py"), "y\n")
        git(other, "add", "-A")
        git(other, "commit", "-qm", "theirs")
        git(other, "push", "-q")
        self.assertNotEqual(self.run_reply().returncode, 0)  # a plain push is rejected, never forced
        self.assertEqual(self.calls(), "")
        self.assertIn("theirs", git(self.origin, "log", "--format=%s", "feat/x"))

    def test_done_card_can_still_post(self):
        s = json.load(open(os.path.join(self.card, "state.json")))
        write(os.path.join(self.card, "state.json"), json.dumps({**s, "current": "done", "awaiting": None}))
        self.assertEqual(self.run_reply().returncode, 0)

    def no_worktree_card(self, card_md):
        """A card whose fix step was skipped: no worktree, PR known only from card.md."""
        self.card = os.path.join(self.tmp, "desk", "pr-9")
        write(os.path.join(self.card, "state.json"),
              json.dumps({"card": "pr-9", "current": "reply", "awaiting": "reply", "steps": STEPS}))
        write(os.path.join(self.card, "card.md"), card_md)
        self.approve(reply=True)
        write(os.path.join(self.card, "reply.json"), json.dumps(
            [{"in_reply_to": 11, "body": "Keeping it"}, {"in_reply_to": None, "body": "Thanks"}]))

    def test_no_worktree_posts_to_the_pr_linked_in_card_md(self):
        # pull/9, while the fake `gh pr view` answers 7: posting to 9 proves the link was used
        self.no_worktree_card("# t\n\nSource: https://github.com/o/r2/pull/9 (open PR)\n"
                              "See also https://github.com/x/y/pull/1\n")
        r = self.run_reply()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("PR #9", r.stdout)
        self.assertIn("api repos/o/r2/pulls/9/comments/11/replies -f body=Keeping it", self.calls())
        self.assertIn("pr comment 9 --repo o/r2 --body-file -\nThanks", self.calls())

    def test_no_worktree_and_no_pr_link_is_refused(self):
        self.no_worktree_card("# t\n\nSource: https://github.com/o/r2/issues/9\n")
        r = self.run_reply()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("card.md", r.stderr)
        self.assertEqual(self.calls(), "")

    def test_two_worktrees_are_refused(self):
        os.makedirs(os.path.join(self.card, "worktrees", "zz"))
        self.assertIn("found 2", self.run_reply().stderr)
        self.assertEqual(self.calls(), "")


if __name__ == "__main__":
    unittest.main()
