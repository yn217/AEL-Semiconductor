"""Focused tests for bounded YAML/ZIP and verified sidecar handles."""
import io
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sael.integration import security_files as files
from sael.integration import security_confidentiality as security


class SecurityFiles(unittest.TestCase):
    def test_yaml_subset_and_limits(self):
        self.assertEqual(files.load_safe_yaml(b"a: [1, true]", max_bytes=32, max_depth=2),
                         {"a": [1, True]})
        for data in (b"a: &x [1]\nb: *x", b"a: 1\na: 2", b"a: !!str 1",
                     b"a: 2025-01-01", b"a: .nan", b"---\na: 1\n---\nb: 2",
                     b"a: [1, [2]]", b"1: value", b"x" * 33):
            with self.subTest(data=data), self.assertRaises(ValueError):
                files.load_safe_yaml(data, max_bytes=32, max_depth=2)
        with self.assertRaises(ValueError):
            files.load_safe_yaml(b"{}", max_bytes=0, max_depth=2)

    def test_archive_members_and_expansion(self):
        def archive(entries):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for name, data in entries:
                    z.writestr(name, data)
            buf.seek(0)
            return zipfile.ZipFile(buf)
        limits = dict(max_entries=4, max_bytes=1000, max_ratio=20, max_depth=3)
        with tempfile.TemporaryDirectory() as root:
            with archive([("a/b.txt", b"abc")]) as z:
                self.assertEqual(files.validate_archive(z, root, **limits), ["a/b.txt"])
            link = zipfile.ZipInfo("link")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            for entries in ([("../escape", b"x")], [(r"C:\escape", b"x")],
                            [("a", b"x"), ("A", b"y")], [("a", b"x"), ("a/b", b"y")],
                            [("big", b"x" * 1001)], [("a/b/c/d", b"x")], [(link, b"target")],
                            [("bomb", b"x" * 900)]):
                with self.subTest(entries=str(entries)[:60]), archive(entries) as z:
                    with self.assertRaises(ValueError):
                        files.validate_archive(z, root, **limits)

    def test_sidecar_checks_snapshot_digest_and_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".sael").mkdir()
            target = root / ".sael" / "record.json"
            old = b'{"kind":"Review","value":"old"}'
            new = b'{"kind":"Review","value":"new"}'
            target.write_bytes(old)
            args = dict(kind="Review", allowed_kinds={"Review"}, expected_snapshot_id="S1",
                        current_snapshot=lambda: "S1", target_digest=security.digest_bytes(old))
            name = ".sael/record.json"
            for change in (dict(kind="Source"), dict(current_snapshot=lambda: "S2"),
                           dict(target_digest=security.digest_bytes(b"stale"))):
                with self.assertRaises(PermissionError):
                    files.write_sidecar_checked(root, name, new, **dict(args, **change))
                self.assertEqual(target.read_bytes(), old)
            with self.assertRaises(ValueError):
                files.write_sidecar_checked(root, "source.json", new, **args)
            with self.assertRaises(PermissionError):
                files.write_sidecar_checked(root, name, b'{"kind":"Source"}', **args)
            other = root / ".sael" / "other"
            other.write_bytes(old)
            original = security.open_checked
            def replaced(root, name, **kw):
                return original(root, ".sael/other" if not kw.get("writable") else name, **kw)
            with mock.patch.object(security, "open_checked", side_effect=replaced):
                with self.assertRaisesRegex(PermissionError, "replaced"):
                    files.write_sidecar_checked(root, name, new, **args)
            self.assertEqual(target.read_bytes(), old)
            self.assertEqual(files.write_sidecar_checked(root, name, new, **args),
                             security.digest_bytes(new))
            self.assertEqual(target.read_bytes(), new)


if __name__ == "__main__":
    unittest.main()
