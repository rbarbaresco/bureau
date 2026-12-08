import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hooks"))
import rules  # noqa: E402

RULES = os.path.join(ROOT, "hooks", "rules.py")
GATE = os.path.join(ROOT, "hooks", "gate.py")
STEPS = [{"id": "plan", "gate": "approve"}, {"id": "build", "gate": "approve", "writes_code": True}]


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class RulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.clone = os.path.join(self.tmp, "clone")
        subprocess.run(["git", "init", "-q", "-b", "main", self.clone], check=True)
        write(os.path.join(self.clone, "AGENTS.md"), "clone rule\n@extra.md\n")
        write(os.path.join(self.clone, "extra.md"), "imported rule\n")
        self.repos = os.path.join(self.tmp, "repos.yaml")
        write(self.repos, f"repos:\n  clone:\n    path: {self.clone}\n")
        self.card = os.path.join(self.tmp, "desk", "ABC-1")  # intake wrote card.md here before any step runs
        os.makedirs(self.card)

    def run_rules(self, *args):
        env = dict(os.environ, BUREAU_REPOS=self.repos)
        return subprocess.run([sys.executable, RULES, *args], capture_output=True, text=True, env=env)

    def worktree(self):
        wt = os.path.join(self.card, "worktrees", "clone")
        write(os.path.join(wt, "AGENTS.md"), "clone rule\n@extra.md\n")
        write(os.path.join(wt, "extra.md"), "imported rule\n")
        write(os.path.join(wt, ".git"), f"gitdir: {self.clone}/.git/worktrees/ABC-1\n")
        return wt

    def test_clone_form_loads_and_acks_before_a_worktree_exists(self):
        r = self.run_rules(self.card, "clone")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("imported rule", r.stdout)
        with open(os.path.join(self.card, "ack.json")) as f:
            self.assertEqual(json.load(f)["clone"], rules.digest(self.clone))

    def test_card_form_prefers_the_worktree_when_it_exists(self):
        wt = self.worktree()
        write(os.path.join(wt, "AGENTS.md"), "worktree rule\n@extra.md\n")
        r = self.run_rules(self.card, "clone")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("worktree rule", r.stdout)
        self.assertNotIn("clone rule", r.stdout)

    def test_code_step_reacks_on_the_worktree_after_a_clone_ack(self):
        self.run_rules(self.card, "clone")  # a read-only step acked from the clone
        wt = self.worktree()
        write(os.path.join(self.card, "state.json"), json.dumps({"current": "build", "steps": STEPS}))
        write(os.path.join(self.card, "approvals.json"), json.dumps({"plan": True}))
        payload = {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(wt, "app.py")}, "cwd": self.card}
        run_gate = lambda: subprocess.run([sys.executable, GATE], input=json.dumps(payload),
                                          capture_output=True, text=True, check=True).stdout
        self.assertIn("rules.py", run_gate())  # the clone's ack does not cover the worktree
        self.run_rules(wt)  # the code step loads the worktree's own rules, as the skill instructs
        self.assertEqual("", run_gate())

    def test_worktree_form_still_validated(self):
        r = self.run_rules(os.path.join(self.tmp, "not-a-worktree"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not a desk worktree", r.stderr)

    def test_unknown_repo_names_the_known_ones(self):
        r = self.run_rules(self.card, "nope")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown repo 'nope'; known: clone", r.stderr)

    def test_missing_clone_is_reported(self):
        write(self.repos, f"repos:\n  clone:\n    path: {self.tmp}/gone\n")
        r = self.run_rules(self.card, "clone")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no clone", r.stderr)

    def test_missing_card_folder_is_reported(self):
        r = self.run_rules(os.path.join(self.tmp, "desk", "nope"), "clone")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no card folder", r.stderr)

    def test_missing_repos_yaml_names_the_copy_command(self):
        env = dict(os.environ, BUREAU_REPOS=os.path.join(self.tmp, "absent.yaml"))
        r = subprocess.run([sys.executable, RULES, self.card, "clone"], capture_output=True, text=True, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not found", r.stderr)
        self.assertIn("repos.yaml.sample", r.stderr)
