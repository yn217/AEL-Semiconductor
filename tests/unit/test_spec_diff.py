from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import source_index
import spec_diff


class SpecDiffTest(unittest.TestCase):
    def test_disk_comparison_matches_in_memory_for_moves_edits_and_duplicates(self):
        with TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old.md", Path(tmp) / "new.md"
            old.write_text("## REQ-A\n\nAlpha\n\n## REQ-B\n\nBeta\n\n"
                           "## REQ-D\n\nOne\n\n## REQ-D\n\nTwo\n\n## REQ-X\n\nGone\n",
                           encoding="utf8")
            new.write_text("## REQ-B\n\nChanged\n\n## REQ-A\n\nAlpha\n\n"
                           "## REQ-D\n\nOne\n\n## REQ-Z\n\nNew\n", encoding="utf8")
            before, after = source_index.open_source(old), source_index.open_source(new)
            expected = spec_diff.compare_sections(spec_diff.sections(before), spec_diff.sections(after))
            self.assertEqual(list(spec_diff.compare_disk_sections(before, after)), expected)

    def test_many_sections_use_sequential_reader(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "many.md"
            path.write_text("# Intro\n\n" + "".join(
                f"## REQ-{i}\n\nBody {i}.\n\n" for i in range(1000)), encoding="utf8")
            source = source_index.open_source(path)
            with patch.object(source, "byte_offset", side_effect=AssertionError("unexpected random seek")):
                sections = spec_diff.sections(source)
            self.assertEqual(len(sections), 1000)
            self.assertEqual(sections["REQ-999"][0]["text"], "Body 999.")

    def test_long_unicode_paragraph_is_hashed_without_truncation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            body = "あ" * 400000
            path.write_bytes(("## REQ-LONG\r\n\r\n" + body + "😀A\r\n").encode("utf8"))
            before = spec_diff.sections(source_index.open_source(path))
            path.write_bytes(("## REQ-LONG\n\n" + body + "😀A\n").encode("utf8"))
            normalized = spec_diff.sections(source_index.open_source(path))
            self.assertEqual(before["REQ-LONG"][0]["textHash"], normalized["REQ-LONG"][0]["textHash"])
            path.write_bytes(("## REQ-LONG\n\n" + body + "😀B\n").encode("utf8"))
            after = spec_diff.sections(source_index.open_source(path))
            self.assertNotEqual(before["REQ-LONG"][0]["textHash"], after["REQ-LONG"][0]["textHash"])
            self.assertLessEqual(len(after["REQ-LONG"][0]["text"]), 2048)
            self.assertEqual(spec_diff.compare_sections(before, after)[0]["kind"], "edit")
            path.write_text("# REQ-" + "A" * (1024**2 + 1) + "\nbody\n", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "heading or fence"):
                spec_diff.sections(source_index.open_source(path))

    def test_git_move_edit_and_shift(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def git(*args):
                subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
            git("init")
            path = root / "spec.md"
            path.write_text("## REQ-A\n\nFirst.\n\n## REQ-B\n\nSecond.\n", encoding="utf8")
            git("add", "spec.md")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "base")
            path.write_text("## REQ-B\n\nSecond changed.\n\n## REQ-A\n\nFirst.\n", encoding="utf8")
            model = SimpleNamespace(records={"ART": {"artifactKind": "spec", "path": "spec.md"}},
                                    sources={"ART": source_index.open_source(path)})
            with patch.object(spec_diff, "DISK_INDEX_THRESHOLD", 0):
                result = spec_diff.compare(model, root, "ART", "HEAD")
            kinds = {change["id"]: change["kind"] for change in result["changes"]}
            self.assertEqual(kinds, {"REQ-A": "move", "REQ-B": "move_and_edit"})
            path.write_text("# Intro\n\n## REQ-A\n\nFirst.\n\n## REQ-B\n\nSecond.\n", encoding="utf8")
            model.sources["ART"] = source_index.open_source(path)
            result = spec_diff.compare(model, root, "ART", "HEAD")
            self.assertTrue(all(change["kind"] == "position_changed" for change in result["changes"]))

    def test_spec_diff_reaches_affected_links_and_keeps_old_approval(self):
        import model_loader
        import reviews
        with TemporaryDirectory() as tmp:
            root = shutil.copytree(ROOT / "examples/sync_fifo", Path(tmp) / "fixture",
                                   ignore=shutil.ignore_patterns(".sael-cache"))
            def git(*args):
                subprocess.run(["git", "-C", str(root), "-c", "user.name=Fixture",
                                "-c", "user.email=fixture@example.invalid", *args],
                               check=True, capture_output=True)
            targets = {"REQ-FIFO-002": "TR-RTL-002", "REQ-FIFO-001": "TR-RTL-001"}
            approvals = {}
            for target in targets.values():
                model = model_loader.load(root)
                state = reviews.describe(model, model.records[target])
                approvals[target] = reviews.write(root, model, "/api/v1/reviews", dict(
                    profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=target,
                    targetDigest=state["targetDigest"], decision="approved", reason="Checked against source"))
            git("init")
            git("add", ".")
            git("commit", "-m", "approved baseline")
            spec = root / "specs/fifo.md"
            original = spec.read_bytes()
            changed = original.replace("readを受理せず".encode("utf8"), "readを受理しない".encode("utf8"))
            self.assertNotEqual(original, changed)
            spec.write_bytes(changed)
            model = model_loader.load(root)
            result = spec_diff.compare(model, root, "ART-SPEC", "HEAD")
            changes = {change["id"]: change["kind"] for change in result["changes"]}
            self.assertEqual(changes, {"REQ-FIFO-002": "edit"})
            affected = {trace["id"] for change in result["changes"] for trace in model.by_kind["Trace"]
                        if trace["from"]["id"] == change["id"]}
            self.assertIn("TR-RTL-002", affected)
            state = reviews.describe(model, model.records["TR-RTL-002"])
            self.assertEqual(state["reviewState"], "stale")
            self.assertEqual(state["previousReviewId"], approvals["TR-RTL-002"])
            self.assertEqual(model.records[approvals["TR-RTL-002"]]["decision"], "approved")
            self.assertNotIn("TR-RTL-002", model.reviews)
            self.assertNotIn("TR-RTL-001", affected)
            links = {link["traceId"]: link for link in reviews.affected_links_for_spec_change(model, "REQ-FIFO-002")}
            self.assertNotIn("TR-RTL-001", links)
            self.assertEqual(links["TR-RTL-002"]["reviewState"], "stale")
            self.assertEqual(links["TR-RTL-002"]["previousReviewId"], approvals["TR-RTL-002"])
            self.assertEqual(links["TR-RTL-002"]["reviewDecision"], "approved")
            self.assertTrue(any(links["TR-RTL-002"]["reviewChanges"].values()))
            self.assertEqual(links["TR-RTL-002"]["targetDigest"], model.target_digest("TR-RTL-002"))
            self.assertEqual(reviews.affected_links_for_spec_change(model, "REQ-NOT-A-SPEC"), [])

    def test_unchanged_spec_yields_no_affected_links(self):
        import model_loader
        with TemporaryDirectory() as tmp:
            root = shutil.copytree(ROOT / "examples/sync_fifo", Path(tmp) / "fixture",
                                   ignore=shutil.ignore_patterns(".sael-cache"))
            for args in (("init",), ("add", "."), ("commit", "-m", "base")):
                subprocess.run(["git", "-C", str(root), "-c", "user.name=Fixture",
                                "-c", "user.email=fixture@example.invalid", *args],
                               check=True, capture_output=True)
            result = spec_diff.compare(model_loader.load(root), root, "ART-SPEC", "HEAD")
            self.assertEqual(result["changes"], [])

    def test_duplicate_is_ambiguous(self):
        a = dict(first=1, title="A", textHash="x")
        result = spec_diff.compare_sections({"REQ-A": [a]}, {"REQ-A": [a, a]})
        self.assertEqual(result[0]["kind"], "ambiguous")


if __name__ == "__main__":
    unittest.main()
