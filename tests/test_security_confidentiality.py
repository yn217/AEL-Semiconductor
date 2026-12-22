import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import security_confidentiality as sc
from model_loader import parse_object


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


if __name__ == "__main__":
    unittest.main()
