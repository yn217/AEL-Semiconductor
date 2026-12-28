import sys
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from source_preview import (read_spec, spec_paths, indexed_line, indexed_position, WINDOW,
                            path_page, _directory_listing, DiskDirectoryListing)
from source_index import Changed, index_files
from project_init import initialize
from types import SimpleNamespace


class PreviewTest(unittest.TestCase):
    def test_excluded_entries_consume_page_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.md").write_text("spec", encoding="utf8")
            (root / "gate.sv").write_text("module gate; endmodule", encoding="utf8")
            initialize(SimpleNamespace(project=None, root=root, profile=None, spec="spec.md",
                rtl="gate.sv", top=None, requirement=[], link=[], no_requirements=True, dry_run=False))
            folder = root / "rtl"
            folder.mkdir()
            for number in range(12):
                (folder / f"ignored_{number:02d}.sv").touch()
            (folder / "visible.sv").touch()
            config_path = root / "sael.project.yaml"
            config = json.loads(config_path.read_text(encoding="utf8"))
            config["roots"]["rtl"] = ["rtl"]
            config["ignore"].append("rtl/ignored_*")
            config_path.write_text(json.dumps(config), encoding="utf8")
            cursor, pages = None, []
            while True:
                page = path_page(root, kind="rtl", cursor=cursor, budget=3)
                pages.append(page)
                cursor = page["nextCursor"]
                if cursor is None:
                    break
                self.assertLess(len(pages), 10)
            self.assertGreater(len(pages), 4)
            self.assertEqual([item for page in pages for item in page["items"]], ["rtl/visible.sv"])
            config["ignore"].append("rtl/visible.sv")
            config_path.write_text(json.dumps(config), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "cursor"):
                path_page(root, kind="rtl", cursor=pages[0]["nextCursor"], budget=3)

    def test_wide_directory_cache_retains_recent_indexes(self):
        from collections import OrderedDict
        with tempfile.TemporaryDirectory() as tmp, \
                patch("source_preview._directory_name_limit", 2), \
                patch("source_preview._directory_disk_limit", 2), \
                patch("source_preview._directory_cache", OrderedDict()), \
                patch("source_preview._directory_weight", 0):
            folders = []
            for i in range(3):
                folder = Path(tmp) / str(i)
                folder.mkdir()
                for n in range(3):
                    (folder / str(n)).touch()
                folders.append(folder)
            first = _directory_listing(folders[0])
            second = _directory_listing(folders[1])
            self.assertIs(_directory_listing(folders[0]), first)
            _directory_listing(folders[2])
            self.assertIs(_directory_listing(folders[0]), first)
            self.assertIsNot(_directory_listing(folders[1]), second)

    def test_wide_directory_pages_reuse_ordered_disk_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.md").write_text("spec", encoding="utf8")
            (root / "gate.sv").write_text("module gate; endmodule", encoding="utf8")
            initialize(SimpleNamespace(project=None, root=root, profile=None, spec="spec.md",
                rtl="gate.sv", top=None, requirement=[], link=[], no_requirements=True, dry_run=False))
            folder = root / "wide"
            folder.mkdir()
            for name in ("z.sv", "甲.sv", "a.sv", "b.sv", "😀.sv", "c.sv"):
                (folder / name).touch()
            config_path = root / "sael.project.yaml"
            config = json.loads(config_path.read_text(encoding="utf8"))
            config["roots"]["rtl"] = ["wide"]
            config_path.write_text(json.dumps(config), encoding="utf8")
            from collections import OrderedDict
            with patch("source_preview._directory_name_limit", 3), \
                    patch("source_preview._directory_cache", OrderedDict()), \
                    patch("source_preview._directory_weight", 0):
                listing = _directory_listing(folder)
                self.assertIsInstance(listing, DiskDirectoryListing)
                self.assertIs(_directory_listing(folder), listing)
                self.assertEqual([name for name, _ in listing.from_name("b.sv")],
                                 ["b.sv", "c.sv", "z.sv", "甲.sv", "😀.sv"])
                cursor, found = None, []
                while True:
                    page = path_page(root, kind="rtl", cursor=cursor, limit=2, budget=2)
                    found.extend(page["items"])
                    cursor = page["nextCursor"]
                    if cursor is None:
                        break
                self.assertEqual(found, ["wide/" + name for name in
                    ("a.sv", "b.sv", "c.sv", "z.sv", "甲.sv", "😀.sv")])
                (folder / "d.sv").touch()
                self.assertIsNot(_directory_listing(folder), listing)

    def test_preview_position_preserves_unicode_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'source.sv'
            prefix = 'first\r\n甲😀乙'
            path.write_bytes((prefix + 'target\n').encode('utf8'))
            source = index_files({'rtl': path}, root)['rtl']
            token = hashlib.sha256(repr(source.stamp).encode()).hexdigest()
            self.assertEqual(indexed_position(source, len(prefix.encode('utf8')), token), (2, 4))
            self.assertEqual(indexed_position(source, len(prefix.encode('utf8')), source.hash), (2, 4))
            with self.assertRaises(Changed):
                indexed_position(source, 0, '0' * 64)
            path.write_bytes(b'changed source with different length')
            with self.assertRaises(Changed):
                indexed_position(source, 0, source.hash)

    def test_search_finds_paths_beyond_initial_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "spec.md").write_text("spec", encoding="utf8")
            (root / "gate.sv").write_text("module gate; endmodule", encoding="utf8")
            initialize(SimpleNamespace(project=None, root=root, profile=None, spec="spec.md",
                rtl="gate.sv", top=None, requirement=[], link=[], no_requirements=True, dry_run=False))
            for number in range(250):
                (root / f"file_{number:03d}.sv").write_text("", encoding="utf8")
            (root / "zz_信号.sv").write_text("", encoding="utf8")
            first = spec_paths(root, limit=20, kind="rtl")
            self.assertTrue(first["truncated"])
            result = spec_paths(root, limit=20, kind="rtl", query=" 信号 ")
            self.assertEqual(result, {"items": ["zz_信号.sv"], "truncated": False})
            self.assertEqual(spec_paths(root, kind="spec", query="信号")["items"], [])
            for query in ("x" * 201, "\0"):
                with self.assertRaises(ValueError):
                    spec_paths(root, kind="rtl", query=query)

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
