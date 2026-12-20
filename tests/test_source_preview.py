import sys
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from source_preview import read_spec, spec_paths, indexed_line, WINDOW
from source_index import Changed, index_files
from project_init import initialize
from types import SimpleNamespace


class PreviewTest(unittest.TestCase):
    def test_indexed_line_reuses_long_line_checkpoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'long.sv'
            prefix = ('甲😀' * 400000 + '\r\n').encode('utf8')
            path.write_bytes(prefix + b'next\n')
            source = index_files({'rtl': path}, root)['rtl']
            token = hashlib.sha256(repr(source.stamp).encode()).hexdigest()
            with patch.object(source, 'coordinate_at_byte', wraps=source.coordinate_at_byte) as locate:
                self.assertEqual(indexed_line(source, len(prefix), token), 2)
                locate.assert_called_once_with(len(prefix))

    def test_indexed_line_uses_same_version_and_sparse_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'large.sv'
            (root / 'cache').mkdir()
            lines = ['甲😀 ' + str(n) + '\r\n' for n in range(900)]
            path.write_bytes(''.join(lines).encode('utf8'))
            source = index_files({'rtl': path}, root, cache=root / 'cache')['rtl']
            token = hashlib.sha256(repr(source.stamp).encode()).hexdigest()
            for line in (1, 2, 256, 257, 513, 900):
                offset = len(''.join(lines[:line-1]).encode('utf8'))
                self.assertEqual(indexed_line(source, offset, token), line)
            with self.assertRaises(Changed):
                indexed_line(source, 0, '0' * 64)
            with self.assertRaises(ValueError):
                indexed_line(source, -1, token)
            path.write_bytes(b'changed')
            with self.assertRaises(Changed):
                indexed_line(source, 0, token)

    def test_bounded_utf8_and_path_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.md").write_text("甲😀" * 20000, encoding="utf8")
            (root / "gate.sv").write_text("module gate; endmodule\n", encoding="utf8")
            initialize(SimpleNamespace(project=None, root=root, profile=None, spec="spec.md",
                rtl="gate.sv", top=None, requirement=[], link=[], no_requirements=True, dry_run=False))
            self.assertEqual(spec_paths(root)["items"], ["spec.md"])
            self.assertEqual(spec_paths(root, kind="rtl")["items"], ["gate.sv"])
            rtl = read_spec(root, None, "gate.sv", 0, kind="rtl")
            self.assertEqual(rtl["text"], (root / "gate.sv").read_bytes().decode("utf8"))
            for path in ("../gate.sv", "spec.md", "sael.project.yaml"):
                with self.assertRaises(ValueError):
                    read_spec(root, None, path, 0, kind="rtl")
            with self.assertRaises(ValueError):
                spec_paths(root, kind="unknown")
            offset, parts, token = 0, [], None
            while offset is not None:
                part = read_spec(root, None, "spec.md", offset, token)
                self.assertLessEqual(len(part["text"].encode("utf8")), WINDOW)
                parts.append(part["text"])
                token = part["version"]
                offset = part["next"]
            self.assertEqual("".join(parts), "甲😀" * 20000)
            for path in ("../spec.md", "gate.sv", "sael.project.yaml", "C:/outside.md"):
                with self.assertRaises(ValueError):
                    read_spec(root, None, path, 0)
            with self.assertRaises(ValueError):
                read_spec(root, None, "spec.md", 1, token)
            (root / "spec.md").write_text("changed", encoding="utf8")
            with self.assertRaises(Changed):
                read_spec(root, None, "spec.md", 0, token)


if __name__ == "__main__":
    unittest.main()
