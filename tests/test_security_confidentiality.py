import os
import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import security_confidentiality as sc


class SecurityConfidentialityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name, "proj")
        self.root.mkdir()
        self.outside = Path(self.tmp.name, "other")
        self.outside.mkdir()
        self.boundary = sc.TrustBoundary("b1", (str(self.root),), ("read", "write"), "loopback", zone="project_root")
        self.policy = sc.AccessPolicy("local", ("a1",), ("sidecar",))

    def tearDown(self):
        self.tmp.cleanup()

    def test_zones_separated(self):
        self.assertEqual(len(set(sc.ZONES)), 5)

    def test_path_inside_and_outside(self):
        self.assertEqual(sc.evaluate_path(self.boundary, self.root / "a.sv").decision, sc.ALLOW)
        self.assertEqual(sc.evaluate_path(self.boundary, self.outside / "a.sv").decision, sc.DENY)
        self.assertEqual(sc.evaluate_path(self.boundary, self.root / ".." / "other" / "a").decision, sc.DENY)

    def test_sibling_prefix_denied(self):
        sibling = Path(self.tmp.name, "proj2")
        sibling.mkdir()
        self.assertEqual(sc.evaluate_path(self.boundary, sibling / "a").decision, sc.DENY)

    def test_symlink_escape_denied(self):
        link = self.root / "link"
        try:
            os.symlink(self.outside, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        self.assertEqual(sc.evaluate_path(self.boundary, link / "a").decision, sc.DENY)

    def test_no_roots_and_invalid_boundary(self):
        self.assertEqual(sc.evaluate_path(sc.TrustBoundary("b", ()), self.root).decision, sc.DENY)
        bad = sc.TrustBoundary("b", (str(self.root),), networkPolicy="lan")
        self.assertEqual(sc.evaluate_path(bad, self.root).decision, sc.UNKNOWN)
        self.assertTrue(sc.validate_boundary(sc.TrustBoundary("", zone="x")))

    def test_operations(self):
        ev = lambda *a, **k: sc.evaluate_operation(self.boundary, self.policy, *a, **k).decision
        self.assertEqual(ev("read"), sc.ALLOW)
        self.assertEqual(ev("delete"), sc.DENY)
        self.assertEqual(ev("write", write_kind="sidecar"), sc.ALLOW)
        self.assertEqual(ev("write", write_kind="rtl"), sc.DENY)
        self.assertEqual(ev("read", deployment="lan"), sc.DENY)
        self.assertEqual(sc.evaluate_operation(self.boundary, sc.AccessPolicy(""), "read").decision, sc.UNKNOWN)

    def test_external_network(self):
        ext = sc.TrustBoundary("e", (), ("send",), "loopback", zone="external_provider")
        self.assertEqual(sc.evaluate_operation(ext, self.policy, "send", network=True).decision, sc.DENY)
        consented = sc.AccessPolicy("local", externalConsentRef="c1")
        self.assertEqual(sc.evaluate_operation(ext, consented, "send", network=True).decision, sc.ALLOW)
        off = sc.TrustBoundary("e", (), ("send",), "none", zone="external_provider")
        self.assertEqual(sc.evaluate_operation(off, consented, "send", network=True).decision, sc.DENY)

    def test_artifact_allowlist(self):
        self.assertEqual(sc.evaluate_artifact(self.policy, "a1").decision, sc.ALLOW)
        self.assertEqual(sc.evaluate_artifact(self.policy, "zz").decision, sc.DENY)

    def test_session_is_not_identity(self):
        self.assertFalse(sc.session_identity("s1")["identityVerified"])

    def test_audit_event(self):
        d = sc.Decision(sc.DENY, "outside allowed roots")
        e = sc.make_audit_event("2026-01-01T00:00:00Z", "s1", "read", {"p": 1, "q": 2}, d)
        self.assertEqual((e.decision, e.reason), ("deny", "outside allowed roots"))
        self.assertEqual(sc.scope_digest({"p": 1, "q": 2}), sc.scope_digest({"q": 2, "p": 1}))
        self.assertNotEqual(sc.scope_digest({"p": 1}), sc.scope_digest({"p": 2}))


if __name__ == "__main__":
    unittest.main()
