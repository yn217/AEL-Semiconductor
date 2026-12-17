from pathlib import Path
import shutil
import json
from importlib.util import find_spec
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model_loader import load
from sael import at_source
import reviews

ROOT = Path(__file__).resolve().parents[1]


class CliRelocationTest(unittest.TestCase):
    @unittest.skipUnless(find_spec("pyslang"), "Install project requirements.txt")
    def test_trace_uses_current_resolved_coordinates(self):
        with tempfile.TemporaryDirectory() as folder:
            project = shutil.copytree(ROOT / "examples/sync_fifo", Path(folder) / "fifo",
                                      ignore=shutil.ignore_patterns(".sael-cache"))
            rtl = project / "rtl/sync_fifo.sv"
            model = load(project)
            anchor_path = project / ".sael/anchors/ANC-RTL-WR-ACCEPT.json"
            anchor = json.loads(anchor_path.read_text("utf8"))
            anchor["snapshot"]["contentHash"] = model.sources["ART-RTL"].hash
            reviews._upgrade_sv_anchor(model, anchor)
            self.assertEqual(anchor["anchorKind"], "sv_ast")
            anchor_path.write_text(json.dumps(anchor), encoding="utf8")
            rtl.write_bytes(b"// inserted\n" * 10 + rtl.read_bytes())
            model = load(project)
            self.assertNotIn("TR-RTL-003-A", at_source(model, "rtl/sync_fifo.sv", 26)["traceIds"])
            self.assertIn("TR-RTL-003-A", at_source(model, "rtl/sync_fifo.sv", 36)["traceIds"])


if __name__ == "__main__":
    unittest.main()
