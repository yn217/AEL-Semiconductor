"""#135 / AT-003, UIA-03, UIA-04: one requirement linked to non-contiguous ranges in two files. Order, count, role and rationale
must agree between the Trace dock and the step navigation, and stepping across the file boundary must land on the right range."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server

REQ = "REQ-FIFO-001"
LINES = {"ANC-NAV-A": 2, "ANC-NAV-B": 6, "ANC-NAV-C": 12}          # gaps between them: non-contiguous
RATIONALE = "NAV: refinement in a second file"


class MultiFileNavigation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        rows = ["module nav;"] + [""] * 13 + ["endmodule"]
        for anchor, line in LINES.items():
            rows[line - 1] = f"  wire {anchor[-1].lower()};"
        data = "\n".join(rows).encode()
        (self.root / "rtl" / "nav.sv").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        base = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fixture")

        def write(folder, record):
            (self.root / ".sael" / folder / (record["id"] + ".json")).write_text(json.dumps(record), "utf8")

        write("artifacts", dict(base, id="ART-NAV", title="rtl/nav.sv", kind="Artifact", artifactKind="rtl",
                                path="rtl/nav.sv", contentHash=digest, profiles=["default"]))
        refs = []
        for order, (key, line) in enumerate(LINES.items()):
            text = rows[line - 1].strip()
            write("anchors", dict(base, id=key, title=key, kind="Anchor", artifact="ART-NAV", anchorKind="range",
                                  locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
                                  snapshot=dict(contentHash=digest, span=dict(startLine=line, startColumn=3,
                                                                              endLine=line, endColumn=3 + len(text)))))
            refs.append(dict(anchorId=key, role="refinement", order=order))
        write("traces", dict(base, id="TR-NAV", title="TR-NAV", kind="Trace", **{"from": {"id": REQ}, "to": {"id": "ART-NAV"}},
                             relation="implemented_by", anchors=refs, role="refinement", rationale=RATIONALE,
                             scope=["default"], origin="manual"))
        self.model = model_loader.load(self.root)

    def test_order_count_role_reason_and_file_switch(self):
        with matrix_server(self.model) as get:
            dock = get("trace-dock/" + REQ, start=0, state="all")
            items = dock["items"]
            self.assertEqual(dock["total"], len(items))
            mine = [i for i in items if i["trace"]["id"] == "TR-NAV"]
            others = [i for i in items if i["trace"]["id"] != "TR-NAV"]
            self.assertEqual([i["ref"]["anchorId"] for i in mine], list(LINES))              # order kept
            self.assertEqual({i["ref"]["role"] for i in mine}, {"refinement"})                  # role
            self.assertEqual({i["trace"]["rationale"] for i in mine}, {RATIONALE})              # reason
            self.assertEqual({i["artifact"]["path"] for i in mine}, {"rtl/nav.sv"})
            self.assertGreaterEqual(len(others), 3)
            self.assertNotIn("rtl/nav.sv", {i["artifact"]["path"] for i in others})             # a second file really is involved
            self.assertGreaterEqual(len(items), 6)
            self.assertEqual({i["anchor"]["valid"] for i in items}, {True})
            lines = [i["anchor"]["snapshot"]["span"]["startLine"] for i in mine]
            self.assertEqual(lines, list(LINES.values()))
            self.assertTrue(all(b - a > 1 for a, b in zip(lines, lines[1:])))                  # non-contiguous

            def walk(direction):
                seen, query = [], {}
                while len(seen) <= len(items):
                    step = get("impact-step/" + REQ, direction=direction, **query)
                    if step is None:
                        return seen
                    seen.append(step["anchor"])
                    query = {"anchor": step["anchor"]["id"]}
                return seen

            forward = walk(1)
            ids = [a["id"] for a in forward]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(set(ids), {i["ref"]["anchorId"] for i in items})                   # every dock entry is stepped to
            files = [a["artifact"] for a in forward]
            switches = sum(1 for a, b in zip(files, files[1:]) if a != b)
            self.assertGreaterEqual(switches, 1)                                                # the step crosses a file boundary
            for a in forward:                                                                   # selection lands on that range
                span = a["snapshot"]["span"]
                if a["id"] in LINES:
                    self.assertEqual((a["artifact"], span["startLine"], span["startColumn"]), ("ART-NAV", LINES[a["id"]], 3))
            self.assertEqual([a["id"] for a in walk(-1)], ids[::-1])
            middle = get("impact-step/" + REQ, direction=1, anchor="ANC-NAV-B")                 # resume inside the second file
            self.assertEqual(middle["anchor"]["id"], "ANC-NAV-C")
            self.assertEqual(get("impact-step/" + REQ, direction=-1, anchor="ANC-NAV-B")["anchor"]["id"], "ANC-NAV-A")


if __name__ == "__main__":
    unittest.main()
