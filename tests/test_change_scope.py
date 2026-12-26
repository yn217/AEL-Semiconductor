import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import change_scope as cs

T = [{"path": "task_router.py", "version": "v1"}, {"path": "model_loader.py", "version": "v2"}]


def manifest(**kw):
    return cs.build_manifest("base1", kw.pop("targets", T), **kw)


class ManifestTest(unittest.TestCase):
    def test_ready_and_deterministic(self):
        a = manifest(required_evidence=[{"path": "docs/x.md", "version": "e1", "reason": "contract"}],
                     non_targets=["docs"])
        b = cs.build_manifest("base1", list(reversed(T)),
                              required_evidence=[{"path": "docs/x.md", "version": "e1", "reason": "contract"}],
                              non_targets=["docs"])
        self.assertEqual(a["status"], "contract_ready")
        self.assertEqual(a["contractDigest"], b["contractDigest"])
        self.assertNotEqual(a["contractDigest"], manifest()["contractDigest"])

    def test_bad_inputs_block(self):
        for targets, code in [([], "no_targets"),
                              ([{"path": "../x.py", "version": "v"}], "invalid_path"),
                              ([{"path": "/etc/x", "version": "v"}], "invalid_path"),
                              ([{"path": "a\\b", "version": "v"}], "invalid_path"),
                              ([{"path": "a.py"}], "version_missing"),
                              ([{"path": "a.py", "version": "v"}, {"path": "./a.py", "version": "v"}],
                               "duplicate_target")]:
            m = cs.build_manifest("b", targets)
            self.assertEqual(m["status"], "blocked", targets)
            self.assertIn(code, [p["code"] for p in m["problems"]])
        self.assertIn("base_missing", [p["code"] for p in cs.build_manifest("", T)["problems"]])
        self.assertIn("target_in_non_target", [p["code"] for p in manifest(non_targets=["task_router.py"])["problems"]])
        self.assertIn("evidence_version_missing",
                      [p["code"] for p in manifest(required_evidence=[{"path": "d.md"}])["problems"]])


class CheckTest(unittest.TestCase):
    def check(self, changes, base="base1", **kw):
        return cs.check_changes(manifest(**kw), base, changes)["status"]

    def test_control_in_scope(self):
        self.assertEqual(self.check([{"path": "task_router.py", "kind": "modified"}]), "in_scope")

    def test_no_change(self):
        self.assertEqual(self.check([]), "no_change")

    def test_out_of_scope_blocked(self):
        r = cs.check_changes(manifest(), "base1", [{"path": "task_router.py", "kind": "modified"},
                                                   {"path": "serve.py", "kind": "added"}])
        self.assertEqual(r["status"], "blocked")
        self.assertEqual(r["violations"], [{"path": "serve.py", "reason": "outside_declared_scope"}])

    def test_rename_out_of_scope_and_delete(self):
        self.assertEqual(self.check([{"path": "serve.py", "oldPath": "task_router.py", "kind": "renamed"}]), "blocked")
        self.assertEqual(self.check([{"path": "task_router.py", "kind": "deleted"}]), "in_scope")

    def test_non_target_blocked(self):
        self.assertEqual(self.check([{"path": "docs/a.md", "kind": "modified"}], non_targets=["docs"]), "blocked")

    def test_unknown_and_traversal(self):
        self.assertEqual(self.check([{"path": "task_router.py", "kind": "unparsed"}]), "unknown")
        self.assertEqual(self.check([{"path": "../task_router.py", "kind": "modified"}]), "unknown")
        self.assertEqual(self.check([{"path": "x", "kind": None}]), "unknown")

    def test_stale_and_invalid(self):
        self.assertEqual(self.check([], base="base2"), "stale")
        self.assertEqual(cs.check_changes(cs.build_manifest("b", []), "b", [])["status"], "invalid")


class FileVersionTest(unittest.TestCase):
    def test_pinned_inputs_detect_change_and_manifest_tampering(self):
        import task_router
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / 'target.py').write_text('old', encoding='utf8')
            (root / 'spec.md').write_text('rule', encoding='utf8')
            manifest = task_router.prepare_change_scope(root, 'base1', ['target.py'],
                                                        evidence_paths=['spec.md'], non_targets=['other'])
            self.assertEqual(cs.verify_inputs(manifest, root, 'base1')['status'], 'verified')
            (root / 'spec.md').write_text('changed', encoding='utf8')
            self.assertEqual(cs.verify_inputs(manifest, root, 'base1')['status'], 'stale')
            self.assertEqual(cs.verify_inputs(dict(manifest, nonTargets=[]), root, 'base1')['status'], 'invalid')
            self.assertEqual(cs.verify_inputs(manifest, root, 'base2')['status'], 'stale')

    def test_version_and_rejections(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.py").write_text("x")
            self.assertEqual(len(cs.file_version(d, "a.py")), 64)
            with self.assertRaises(ValueError):
                cs.file_version(d, "missing.py")
            with self.assertRaises(ValueError):
                cs.file_version(d, "../a.py")
            try:
                os.symlink(Path(d) / "a.py", Path(d) / "l.py")
            except (OSError, NotImplementedError):
                return
            with self.assertRaises(ValueError):
                cs.file_version(d, "l.py")


if __name__ == "__main__":
    unittest.main()
