import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fifo_scoreboard_links import register_links
from run_fifo_sim import CASES
import model_loader


class ScoreboardLinksTest(unittest.TestCase):
    def test_generated_draft_links_resolve_to_real_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "fifo"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))
            self.assertEqual((ROOT / "tests/rtl/fifo_verilator.cpp").read_bytes(),
                             (project / "verif/fifo_verilator.cpp").read_bytes())
            before = model_loader.load(project)
            register_links(project, [before.records[pid] for pid in CASES])
            model = model_loader.load(project)
            self.assertFalse(model.fatal)
            self.assertEqual(model.records["ANC-SB-ACCEPT"]["revision"],
                             before.records["ANC-SB-ACCEPT"]["revision"])
            for pid in CASES:
                suffix = pid.removeprefix('VP-')
                trace = model.records['TR-ST-SB-' + suffix]
                self.assertEqual(trace['relation'], 'realized_by')
                self.assertEqual(trace['from']['fieldId'], 'ST-01')
                self.assertIn('ANC-SB-ST-' + suffix, model.resolved)
            traces = [r for r in model.records.values() if r["id"].startswith("TR-SB-")]
            self.assertEqual(len(traces), sum(len(before.records[p]["expected"]) for p in CASES))
            for trace in traces:
                self.assertEqual(trace["lifecycle"], "draft")
                self.assertEqual(trace["origin"], "imported")
                for ref in trace["anchors"]:
                    self.assertIn(ref["anchorId"], model.resolved)
                    self.assertEqual(model.records[ref["anchorId"]]["artifact"], "ART-FIFO-SCOREBOARD")

    def test_changed_checker_requires_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "verif").mkdir()
            (project / "verif/fifo_verilator.cpp").write_text("// changed\n", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "check changed"):
                register_links(project, [])

    def test_existing_draft_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "verif").mkdir()
            shutil.copyfile(ROOT / "examples/sync_fifo/verif/fifo_verilator.cpp",
                            project / "verif/fifo_verilator.cpp")
            anchors = project / ".sael/anchors"
            anchors.mkdir(parents=True)
            existing = anchors / "ANC-SB-ACCEPT.json"
            existing.write_text("existing draft", encoding="utf8")
            with self.assertRaises(FileExistsError):
                register_links(project, [])
            self.assertEqual(existing.read_text(encoding="utf8"), "existing draft")


if __name__ == "__main__":
    unittest.main()
