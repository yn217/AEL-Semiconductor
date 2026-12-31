import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.project.worktree_scope_candidate import plan_worktree_scope, validate_worktree_scope


@unittest.skipUnless(shutil.which("git"), "git not installed")
class WorktreeScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name).resolve()
        self.repo, self.a, self.b = base / "repo", base / "a", base / "b"
        self.repo.mkdir()
        self.env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_TERMINAL_PROMPT="0")
        self.git(self.repo, "init", "-q")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "base")
        self.git(self.repo, "worktree", "add", "-q", "-b", "a", str(self.a))
        self.git(self.repo, "worktree", "add", "-q", "-b", "b", str(self.b))

    def git(self, root, *args):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=fixture",
                        "-c", "user.email=fixture@example.invalid", "-c",
                        "core.hooksPath=" + os.devnull, *args],
                       check=True, capture_output=True, env=self.env)

    def plan(self, root, **kw):
        args = dict(project_id="P", snapshot_id="S1", profile_id="default",
                    requirements="req.md", index="index.sqlite", output="out/result.json")
        args.update(kw)
        return plan_worktree_scope(root, **args)

    def test_same_repo_separate_paths_and_persistent_namespaces(self):
        a, b = self.plan(self.a), self.plan(self.b)
        self.assertEqual(a["commonDir"], b["commonDir"])
        self.assertEqual(a["headCommit"], b["headCommit"])
        self.assertNotEqual(a["cacheNamespace"], b["cacheNamespace"])
        for name in ("requirements", "index", "output"):
            self.assertNotEqual(a["paths"][name], b["paths"][name])
        self.assertTrue(validate_worktree_scope(a, self.a))
        self.assertFalse(validate_worktree_scope(a, self.b))
        self.assertNotEqual(a["cacheNamespace"], self.plan(self.a, snapshot_id="S2")["cacheNamespace"])

    def test_revision_change_invalidates_only_its_worktree(self):
        a, b = self.plan(self.a), self.plan(self.b)
        self.git(self.a, "commit", "-q", "--allow-empty", "-m", "next")
        self.assertFalse(validate_worktree_scope(a, self.a))
        self.assertTrue(validate_worktree_scope(b, self.b))
        self.assertNotEqual(a["cacheNamespace"], self.plan(self.a)["cacheNamespace"])

    def test_reject_escaping_colliding_and_unknown_inputs(self):
        for value in ("../outside", r"..\outside", r"C:\outside", str(self.b / "out")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.plan(self.a, output=value)
        with self.assertRaises(ValueError):
            self.plan(self.a, output="req.md")
        with self.assertRaises(ValueError):
            self.plan(self.a, snapshot_id="")
        with self.assertRaises(ValueError):
            self.plan(Path(self.tmp.name))

    def test_saved_plan_revalidates_input_content_paths_namespace_and_scope(self):
        (self.a / "req.md").write_text("version one", encoding="utf-8")
        plan = self.plan(self.a)
        self.assertTrue(validate_worktree_scope(plan, self.a, snapshot_id="S1", profile_id="default"))
        self.assertFalse(validate_worktree_scope(plan, self.a, snapshot_id="S2"))
        self.assertFalse(validate_worktree_scope(dict(plan, cacheNamespace="forged"), self.a))
        changed = dict(plan, paths=dict(plan["paths"], output=plan["paths"]["index"]))
        self.assertFalse(validate_worktree_scope(changed, self.a))
        (self.a / "req.md").write_text("version two", encoding="utf-8")
        self.assertFalse(validate_worktree_scope(plan, self.a))
        self.assertNotEqual(plan["cacheNamespace"], self.plan(self.a)["cacheNamespace"])


if __name__ == "__main__":
    unittest.main()
