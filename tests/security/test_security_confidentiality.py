import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import security_confidentiality as sc
from provider_test_policy import work_policy
from model_loader import parse_object
from providers import ResponsesAdapter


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

    def _zones(self, dep_root):
        T = sc.TrustBoundary
        return [T("p", (str(self.root),), ("read",), zone="project_root"),
                T("d", (str(dep_root),), ("read",), zone="dependency_root"),
                T("c", (), ("read",), "loopback", zone="core_api"),
                T("b", (), (), "loopback", zone="browser"),
                T("x", (), ("send",), zone="external_provider")]

    def test_zone_separation_ok_and_dependency_vs_project_root(self):
        zones = self._zones(self.outside)
        self.assertEqual(sc.check_zone_separation(zones), [])
        self.assertEqual(sc.evaluate_zone_path(zones, "project_root", self.root / "a").decision, sc.ALLOW)
        self.assertEqual(sc.evaluate_zone_path(zones, "project_root", self.outside / "a").decision, sc.DENY)
        self.assertEqual(sc.evaluate_zone_path(zones, "dependency_root", self.outside / "a").decision, sc.ALLOW)
        self.assertEqual(sc.evaluate_zone_path(zones, "dependency_root", self.root / "a").decision, sc.DENY)

    def test_zone_separation_rejects_overlap_duplicate_undefined(self):
        nested = self.root / "deps"
        nested.mkdir()
        self.assertTrue(sc.check_zone_separation(self._zones(nested)))
        self.assertEqual(sc.evaluate_zone_path(self._zones(nested), "project_root", self.root).decision, sc.UNKNOWN)
        dup = self._zones(self.outside) + [sc.TrustBoundary("p2", (), (), zone="browser")]
        self.assertTrue(sc.check_zone_separation(dup))
        self.assertTrue(sc.check_zone_separation([sc.TrustBoundary("n", ())]))
        self.assertEqual(sc.evaluate_zone_path(self._zones(self.outside)[:2], "browser", self.root).decision, sc.UNKNOWN)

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


class HostSessionTests(unittest.TestCase):
    def test_host_origin(self):
        ok = sc.host_origin_allowed
        self.assertTrue(ok("127.0.0.1:80", None, 80))
        self.assertTrue(ok("localhost:80", "http://localhost:80", 80, write=True))
        self.assertFalse(ok("evil.example:80", None, 80))
        self.assertFalse(ok("127.0.0.1:81", None, 80))
        self.assertFalse(ok("127.0.0.1:80", "http://evil.example", 80))
        self.assertFalse(ok("127.0.0.1:80", None, 80, write=True))
        self.assertFalse(ok("127.0.0.1:80", None, 80, fetch_site="cross-site"))
        self.assertTrue(ok("127.0.0.1:80", None, 80, fetch_site="same-site", navigation=True))

    def test_session_and_token_redaction(self):
        self.assertTrue(sc.session_valid("abc", "abc"))
        self.assertFalse(sc.session_valid("", "abc"))
        self.assertFalse(sc.session_valid("abc", ""))
        self.assertNotIn("abc", sc.redact_token("url?t=abc", "abc"))
        self.assertTrue(sc.contains_token({"u": "x abc"}, "abc"))

    def test_csp(self):
        self.assertIn("default-src 'self'", sc.CSP)
        self.assertIn("frame-ancestors 'none'", sc.CSP)


class PathTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        (self.root / "a.txt").write_text("x")

    def tearDown(self):
        self.tmp.cleanup()

    def test_accepts_inside(self):
        self.assertEqual(sc.check_relative_path(self.root, "a.txt"), (self.root / "a.txt").resolve())
        self.assertEqual(sc.check_relative_path(self.root, "new/b.txt").name, "b.txt")

    def test_rejects_bad_paths(self):
        for name in ("../x", "a/../../x", "/etc/passwd", "C:\\x", "\\\\host\\share\\x",
                     "//host/share/x", "\\\\?\\C:\\x", "a\0b", "", "CON", "dir/NUL"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                sc.check_relative_path(self.root, name)

    def test_rejects_symlink_escape(self):
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        try:
            os.symlink(outside, self.root / "link", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        with self.assertRaises(ValueError):
            sc.check_relative_path(self.root, "link/x")

    def test_open_checked_reads(self):
        with sc.open_checked(self.root, "a.txt") as handle:
            self.assertEqual(handle.read(), b"x")

    def test_archive_member(self):
        with self.assertRaises(ValueError):
            sc.check_archive_member(self.root, "../evil")
        self.assertEqual(sc.check_archive_member(self.root, "d/f").name, "f")


class WriteLimitTests(unittest.TestCase):
    def test_write(self):
        w = sc.check_write
        allowed = {"sidecar"}
        self.assertEqual(w("sidecar", allowed, "s1", "s1", "d", "d")[0], "ok")
        self.assertEqual(w("source", allowed, "s1", "s1", "d", "d")[0], "rejected")
        self.assertEqual(w("sidecar", allowed, "", "s1", "d", "d")[0], "rejected")
        self.assertEqual(w("sidecar", allowed, "s0", "s1", "d", "d")[0], "conflict")
        self.assertEqual(w("sidecar", allowed, "s1", "s1", "d", "e")[0], "conflict")
        self.assertEqual(w("sidecar", allowed, "s1", None, "d", "d")[0], "unknown")

    def test_limits_unknown_until_configured(self):
        self.assertEqual(set(sc.check_limits(10, 1, 2, None).values()), {"unknown"})
        r = sc.check_limits(100, 1, 5, {"maxSize": 50, "maxRatio": 1000, "maxDepth": 5})
        self.assertEqual((r["maxSize"], r["maxRatio"], r["maxDepth"]), ("exceeded", "ok", "ok"))


class SqlExecTests(unittest.TestCase):
    def test_sql(self):
        sc.check_sql("select * from t where a = ?", ("x",))
        for sql, params in (("select 1 where a = 'x'", ()), ("select 1; drop table t", ()),
                            ("select ?", ())):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                sc.check_sql(sql, params)
        db = sqlite3.connect(":memory:")
        db.execute("create table t(a)")
        sc.check_sql("select * from t where a = ?", ("' or 1=1 --",))
        self.assertEqual(db.execute("select * from t where a = ?", ("' or 1=1 --",)).fetchall(), [])

    def test_external_args(self):
        allowed = {"git": {"--version"}}
        self.assertEqual(sc.check_external_args(["git", "--version"], allowed), ["git", "--version"])
        for argv in (["rm", "-rf"], ["git", "--exec-path=x"], []):
            with self.subTest(argv=argv), self.assertRaises(ValueError):
                sc.check_external_args(argv, allowed)


class YamlTests(unittest.TestCase):
    def test_safe_subset(self):
        self.assertEqual(parse_object(b"a: 1\n", Path("x.yaml")), {"a": 1})
        for text in (b"a: &x 1\nb: *x\n", b"a: !!python/object/apply:os.system ['x']\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_object(text, Path("x.yaml"))


# Doc 97 8.3 / 87 7.3: pre-send check, redaction, export preview (SEC-D04, SEC-D05)
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)
BASE = {"id": "POL-1", "allowedProviderIds": ["ASTRA"], "allowedArtifactIds": ["ART-RTL"],
        "allowedClassification": ["internal"], "allowExternal": True,
        "expiresAt": "2027-01-01T00:00:00Z", "approvalRef": "APPROVAL-1"}


def policy(**over):
    return sc.parse_policy({**BASE, **over})


class PolicyTests(unittest.TestCase):
    def test_allowed(self):
        self.assertEqual(sc.check_send(policy(), "ASTRA", ["ART-RTL"], "internal", NOW), [])

    def test_default_deny_without_policy_or_external(self):
        self.assertEqual(sc.check_send(None, "ASTRA", ["ART-RTL"], "internal", NOW), ["no-policy"])
        self.assertIn("external-off", sc.check_send(policy(allowExternal=False), "ASTRA", ["ART-RTL"], "internal", NOW))

    def test_one_unlisted_artifact_blocks_all(self):
        self.assertIn("artifact-not-allowed", sc.check_send(policy(), "ASTRA", ["ART-RTL", "ART-X"], "internal", NOW))

    def test_provider_classification_and_empty_manifest(self):
        self.assertIn("provider-not-allowed", sc.check_send(policy(), "OTHER", ["ART-RTL"], "internal", NOW))
        self.assertIn("classification-not-allowed", sc.check_send(policy(), "ASTRA", ["ART-RTL"], "secret", NOW))
        self.assertIn("manifest-empty", sc.check_send(policy(), "ASTRA", [], "internal", NOW))

    def test_expiry_boundary_and_unknown(self):
        self.assertIn("policy-expired", sc.check_send(policy(expiresAt="2026-12-22T00:00:00Z"), "ASTRA", ["ART-RTL"], "internal", NOW))
        for bad in ("tomorrow", "2027-01-01T00:00:00"):
            self.assertIn("expiry-unknown", sc.check_send(policy(expiresAt=bad), "ASTRA", ["ART-RTL"], "internal", NOW))

    def test_telemetry_default_off_and_only_explicit_true_enables(self):
        for settings in (None, {}, {"telemetry": False}, {"telemetry": "true"}, {"telemetry": 1}, "on", []):
            self.assertFalse(sc.telemetry_enabled(settings))
        self.assertTrue(sc.telemetry_enabled({"telemetry": True}))

    def test_unknown_values_are_never_reported_as_allowed(self):
        for bad in ("", "2027", None, "9999-99-99T00:00:00Z"):
            try:
                p = policy(expiresAt=bad)
            except ValueError:
                continue
            reasons = sc.check_send(p, "ASTRA", ["ART-RTL"], "internal", NOW)
            self.assertIn("expiry-unknown", reasons)
        self.assertNotEqual(sc.check_send(policy(), None, ["ART-RTL"], "internal", NOW), [])
        self.assertNotEqual(sc.check_send(policy(), "ASTRA", ["ART-RTL"], None, NOW), [])
        with self.assertRaises(sc.SendDenied):
            sc.require_send(policy(expiresAt="tomorrow"), "ASTRA", ["ART-RTL"], "internal", NOW)

    def test_malformed_policy_rejected(self):
        for over in ({"allowExternal": "true"}, {"allowedProviderIds": "ASTRA"}, {"extra": 1}):
            with self.assertRaises(ValueError):
                policy(**over)
        with self.assertRaises(ValueError):
            sc.parse_policy({"id": "P"})


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.task = SimpleNamespace(task_id="T", snapshot_id="s", profile_id="d", kind="propose_rtl_links",
                                    sensitivity="internal")
        ref = SimpleNamespace(artifact_id="ART-RTL", range_id="R", start_byte=0, end_byte=3,
                              start_line=1, end_line=1, digest="a" * 64)
        self.assignment = SimpleNamespace(preamble=b'{"requirements": []}', contexts=((ref, b"rtl"),), input_digest="b" * 64)

    def test_denied_send_does_not_touch_network(self):
        adapter = ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "K_TEST",
                                   send_policy=policy(allowedArtifactIds=["ART-OTHER"]), enforce_send_policy=True,
                                   ai_policy=work_policy(), ai_policy_external_send_enabled=True)
        with patch.dict(os.environ, {"K_TEST": "secret-value-1"}), patch("providers._open_provider") as call:
            with self.assertRaises(sc.SendDenied) as ctx:
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()
        self.assertIn("artifact-not-allowed", ctx.exception.reasons)
        self.assertIn("classification-unknown", ctx.exception.reasons)
        self.assertNotIn("secret-value-1", str(ctx.exception))

    def test_enforced_without_policy_denies(self):
        adapter = ResponsesAdapter("ASTRA", "m", "https://api.openai.com/v1", "K_TEST", enforce_send_policy=True,
                                   ai_policy=work_policy(), ai_policy_external_send_enabled=True)
        with patch.dict(os.environ, {"K_TEST": "secret-value-1"}), patch("providers._open_provider") as call:
            with self.assertRaises(sc.SendDenied):
                adapter.generate(self.task, self.assignment)
        call.assert_not_called()


class RedactionTests(unittest.TestCase):
    def test_redacts_tokens_and_known_secrets(self):
        text = ("Authorization: Bearer abcdef123456 X-SAEL-Session: tok123456 "
                "GET /api?token=zzzz1234&a=1 key sk-abcdefgh12345 env=hunter2pass")
        out = sc.redact(text, secrets=("hunter2pass",))
        for leaked in ("abcdef123456", "tok123456", "zzzz1234", "sk-abcdefgh12345", "hunter2pass"):
            self.assertNotIn(leaked, out)
        self.assertIn("a=1", out)

    def test_plain_text_unchanged(self):
        self.assertEqual(sc.redact("fifo depth 8"), "fifo depth 8")

    def test_export_preview_is_not_written_and_counts(self):
        preview = sc.export_preview(["ok", "Bearer abcdef123456"])
        self.assertFalse(preview["written"])
        self.assertTrue(preview["requiresConfirmation"])
        self.assertEqual((preview["lineCount"], preview["redactedLineCount"]), (2, 1))
        self.assertNotIn("abcdef123456", str(preview))

    def test_secret_values_from_env_only(self):
        with patch.dict(os.environ, {"K_A": "longsecret", "K_B": "ab"}):
            self.assertEqual(sc.secret_values(["K_A", "K_B", "K_MISSING"]), ("longsecret",))


if __name__ == "__main__":
    unittest.main()
