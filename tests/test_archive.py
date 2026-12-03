import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import archive  # noqa: E402
import desk as deskmod  # noqa: E402


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.clone = os.path.join(self.tmp, "clone")
        remote = os.path.join(self.tmp, "remote.git")
        git("init", "-q", "-b", "main", self.clone)
        git("-C", self.clone, "commit", "-q", "--allow-empty", "-m", "init")
        git("init", "-q", "--bare", remote)
        git("-C", self.clone, "remote", "add", "origin", remote)
        self.desk = os.path.join(self.tmp, "desk")

    def card(self, cid="A-1", current="done", worktree=True, push=True, state=True):
        d = os.path.join(self.desk, cid)
        os.makedirs(d)
        if state:
            with open(os.path.join(d, "state.json"), "w") as f:
                json.dump({"current": current}, f)
        if worktree:
            wt = os.path.join(d, "worktrees", "clone")
            git("-C", self.clone, "worktree", "add", "-q", "-b", "bureau/" + cid, wt, "main")
            if push:
                git("-C", wt, "push", "-q", "-u", "origin", "bureau/" + cid)
        return d

    def run_archive(self, d, force=False):
        return archive.archive(d, desk=self.desk, force=force)

    def refused(self, d, msg=""):
        with self.assertRaises(SystemExit) as cm:
            self.run_archive(d)
        self.assertIn(msg, str(cm.exception))
        self.assertTrue(os.path.isdir(d))

    def test_moves_card_and_removes_worktree(self):
        d = self.card()
        dest = self.run_archive(d)
        self.assertEqual(dest, os.path.join(self.desk, ".archive", "A-1"))
        self.assertFalse(os.path.exists(d))
        self.assertTrue(os.path.exists(os.path.join(dest, "state.json")))
        self.assertFalse(os.path.exists(os.path.join(dest, "worktrees")))
        listing = subprocess.run(["git", "-C", self.clone, "worktree", "list"], capture_output=True, text=True).stdout
        self.assertNotIn("A-1", listing)

    def test_archived_card_is_invisible_to_desk_scans(self):
        self.card("A-0", worktree=False)
        self.run_archive(self.card(worktree=False))
        self.assertEqual([r.split("\t")[0] for r in deskmod.list_cards(self.desk)], ["A-0"])
        found = glob.glob(os.path.join(self.desk, "**", "state.json"), recursive=True)  # what hooks/approve.py and sessions.cards() do
        self.assertEqual(found, [os.path.join(self.desk, "A-0", "state.json")])

    def test_card_without_worktree(self):  # e.g. a card that only produced a Confluence page
        self.run_archive(self.card(worktree=False))
        self.assertTrue(os.path.isdir(os.path.join(self.desk, ".archive", "A-1")))

    def test_refuses_not_done_and_corrupt_state(self):
        self.refused(self.card(current="build"))
        d = os.path.join(self.desk, "B-2")
        os.makedirs(d)
        with open(os.path.join(d, "state.json"), "w") as f:
            f.write("{")
        self.refused(d)

    def test_archives_card_with_no_state_json(self):
        d = os.path.join(self.desk, "B-1")
        os.makedirs(d)
        dest = self.run_archive(d)
        self.assertFalse(os.path.exists(d))
        self.assertTrue(os.path.isdir(dest))

    def test_refuses_no_state_card_held_by_another_live_session(self):
        self.refused(self.claimed(me=1, state=False))

    def test_refuses_dirty_and_unpushed(self):
        d = self.card("A-2")
        open(os.path.join(d, "worktrees", "clone", "new.txt"), "w").close()
        self.refused(d)
        d = self.card("A-4")
        git("-C", os.path.join(d, "worktrees", "clone"), "commit", "-q", "--allow-empty", "-m", "ahead")
        self.refused(d)

    def test_archives_a_branch_pushed_to_a_pr_branch_without_upstream(self):
        d = self.card("A-3", push=False)
        git("-C", os.path.join(d, "worktrees", "clone"), "push", "-q", "origin", "bureau/A-3:pr-116")  # no -u, like a pr-review card's push
        dest = self.run_archive(d)
        self.assertEqual(dest, os.path.join(self.desk, ".archive", "A-3"))

    def test_force_archives_dirty_and_unpushed_but_keeps_the_branch(self):
        d = self.card("A-5", push=False)
        open(os.path.join(d, "worktrees", "clone", "new.txt"), "w").close()
        with self.assertRaises(SystemExit) as cm:
            self.run_archive(d)
        self.assertIn("uncommitted changes", str(cm.exception))
        self.assertIn("not fully pushed", str(cm.exception))
        self.assertIn("--force", str(cm.exception))
        dest = self.run_archive(d, force=True)
        self.assertTrue(os.path.isdir(dest))
        branches = subprocess.run(["git", "-C", self.clone, "branch", "--list", "bureau/A-5"], capture_output=True, text=True).stdout
        self.assertIn("bureau/A-5", branches)

    def test_force_does_not_override_other_refusals(self):
        with self.assertRaises(SystemExit):
            self.run_archive(self.card(current="build"), force=True)
        d = self.card("A-6")
        os.makedirs(os.path.join(d, "worktrees", "zzz"))
        with self.assertRaises(SystemExit):
            self.run_archive(d, force=True)

    def test_refuses_existing_archive_and_bad_id(self):
        d = self.card()
        os.makedirs(os.path.join(self.desk, ".archive", "A-1"))
        self.refused(d)

    def test_refuses_nested_and_outside_cards(self):
        nested = os.path.join(self.desk, "group", "X")
        os.makedirs(nested)
        with open(os.path.join(nested, "state.json"), "w") as f:
            json.dump({"current": "done"}, f)
        self.refused(nested, "not a card directly under")
        outside = os.path.join(self.tmp, "elsewhere", "Y")
        os.makedirs(outside)
        with open(os.path.join(outside, "state.json"), "w") as f:
            json.dump({"current": "done"}, f)
        self.refused(outside, "not a card directly under")
        with self.assertRaises(SystemExit):
            self.run_archive(os.path.join(self.desk, ".."))

    def test_refuses_non_git_dir_under_worktrees_before_removing_anything(self):
        d = self.card()
        os.makedirs(os.path.join(d, "worktrees", "zzz"))
        self.refused(d, "not a git worktree")
        self.assertTrue(os.path.isdir(os.path.join(d, "worktrees", "clone")))

    def test_card_with_two_worktrees(self):
        d = self.card()
        wt2 = os.path.join(d, "worktrees", "other")
        git("-C", self.clone, "worktree", "add", "-q", "-b", "bureau/A-1b", wt2, "main")
        git("-C", wt2, "push", "-q", "-u", "origin", "bureau/A-1b")
        dest = self.run_archive(d)
        self.assertFalse(os.path.exists(os.path.join(dest, "worktrees")))
        listing = subprocess.run(["git", "-C", self.clone, "worktree", "list"], capture_output=True, text=True).stdout
        self.assertEqual(len(listing.strip().splitlines()), 1)

    def child(self, parent, cid, current="done"):
        d = os.path.join(parent, cid)
        os.makedirs(d)
        with open(os.path.join(d, "state.json"), "w") as f:
            json.dump({"current": current, "parent": os.path.basename(parent)}, f)
        wt = os.path.join(d, "worktrees", "clone")
        git("-C", self.clone, "worktree", "add", "-q", "-b", "bureau/" + cid, wt, "main")
        git("-C", wt, "push", "-q", "-u", "origin", "bureau/" + cid)
        return d

    def test_parent_refused_until_every_child_is_done(self):
        d = self.card(worktree=False)
        self.child(d, "A-1-1")
        self.child(d, "A-1-2", current="build")
        self.refused(d, "A-1-2")

    def test_parent_archive_removes_the_childrens_worktrees(self):
        d = self.card(worktree=False)
        self.child(d, "A-1-1")
        dest = self.run_archive(d)
        self.assertTrue(os.path.exists(os.path.join(dest, "A-1-1", "state.json")))
        listing = subprocess.run(["git", "-C", self.clone, "worktree", "list"], capture_output=True, text=True).stdout
        self.assertEqual(len(listing.strip().splitlines()), 1)

    def test_parent_refused_when_a_child_is_unpushed(self):
        d = self.card(worktree=False)
        c = self.child(d, "A-1-1")
        open(os.path.join(c, "worktrees", "clone", "f"), "w").close()
        self.refused(d, "A-1-1")

    def claimed(self, me, state=True):
        """A card claimed by a live process (the test runner's parent); `me` is the pid the script sees as its claude."""
        d = self.card(worktree=False, state=state)
        with open(os.path.join(d, "sessions.jsonl"), "w") as f:
            f.write(json.dumps({"event": "claim", "session": "s", "pid": os.getppid()}) + "\n")
        from archive import sessions
        sessions.NAME = sessions.comm(os.getppid())
        self.addCleanup(setattr, sessions, "NAME", "claude")
        os.environ["BUREAU_CLAUDE_PID"] = str(me)
        self.addCleanup(os.environ.pop, "BUREAU_CLAUDE_PID", None)
        return d

    def test_refuses_card_held_by_another_live_session(self):
        self.refused(self.claimed(me=1))

    def test_archives_card_held_by_my_own_session(self):
        self.run_archive(self.claimed(me=os.getppid()))
        self.assertTrue(os.path.isdir(os.path.join(self.desk, ".archive", "A-1")))


if __name__ == "__main__":
    unittest.main()
