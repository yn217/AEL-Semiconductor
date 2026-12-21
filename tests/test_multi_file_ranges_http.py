"""#56 / PRD-005: one requirement linked to many non-contiguous ranges across two files. Every range must be reachable through
the Workbench routes: the totals, the page boundary (100), going back a page and the set of files all have to agree."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import model_loader
from test_matrix_coverage_http import matrix_server

REQ = "REQ-FIFO-001"
EXTRA = 130


class MultiFileRanges(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        lines = ["module extra;"]
        for n in range(EXTRA):                                                          # one blank line between ranges: non-contiguous
            lines += [f"  wire r{n:03d};", ""]
        lines.append("endmodule")
        data = "\n".join(lines).encode()
        (self.root / "rtl" / "extra.sv").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        base = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="fixture")

        def write(folder, record):
            (self.root / ".sael" / folder / (record["id"] + ".json")).write_text(json.dumps(record), "utf8")

        write("artifacts", dict(base, id="ART-EXTRA", title="rtl/extra.sv", kind="Artifact", artifactKind="rtl",
                                path="rtl/extra.sv", contentHash=digest, profiles=["default"]))
        refs = []
        for n in range(EXTRA):
            key = f"ANC-EXTRA-{n:03d}"
            text = f"wire r{n:03d};"
            line = 2 + 2 * n
            write("anchors", dict(base, id=key, title=key, kind="Anchor", artifact="ART-EXTRA", anchorKind="range",
                                  locator=dict(type="range", textHash=hashlib.sha256(text.encode()).hexdigest()),
                                  snapshot=dict(contentHash=digest, span=dict(startLine=line, startColumn=3,
                                                                              endLine=line, endColumn=3 + len(text)))))
            refs.append(dict(anchorId=key, role="implementation", order=n))
        write("traces", dict(base, id="TR-EXTRA", title="TR-EXTRA", kind="Trace", **{"from": {"id": REQ}, "to": {"id": "ART-EXTRA"}},
                             relation="implemented_by", anchors=refs, role="implementation", rationale="fixture",
                             scope=["default"], origin="manual"))
        self.model = model_loader.load(self.root)
        original = next(t for t in self.model.by_kind["Trace"] if t["from"]["id"] == REQ and t["id"] != "TR-EXTRA"
                        and t["relation"] == "implemented_by")
        self.expected = {a["anchorId"] for a in original["anchors"]} | {a["anchorId"] for a in refs}

    def test_every_range_of_both_files_is_reachable_with_matching_totals(self):
        self.assertGreaterEqual(len(self.expected), EXTRA + 3)
        with matrix_server(self.model) as get:
            first = get("trace-dock/" + REQ, start=0, state="all")
            total = len(self.expected)
            self.assertEqual((first["total"], len(first["items"]), first["offset"]), (total, 100, 0))
            second = get("trace-dock/" + REQ, start=100, state="all")
            self.assertEqual((second["total"], len(second["items"]), second["offset"]), (total, total - 100, 100))
            seen = [i["ref"]["anchorId"] for i in first["items"] + second["items"]]
            self.assertEqual(len(seen), total)                                             # no range twice
            self.assertEqual(set(seen), self.expected)                                     # none lost
            self.assertTrue(all(i["anchor"]["valid"] for i in first["items"] + second["items"]))
            self.assertEqual({i["artifact"]["path"] for i in first["items"] + second["items"]}, {"rtl/sync_fifo.sv", "rtl/extra.sv"})
            spans = [(i["anchor"]["artifact"], i["anchor"]["snapshot"]["span"]["startLine"]) for i in first["items"] + second["items"]]
            self.assertEqual(len(spans), len(set(spans)))
            self.assertEqual(get("trace-dock/" + REQ, start=0, state="all")["items"], first["items"])   # going back is stable
            middle = get("trace-dock/" + REQ, start=50, state="all")                        # jumping back to a position inside a page
            self.assertEqual(middle["items"], (first["items"] + second["items"])[50:150])
            end = get("trace-dock/" + REQ, start=total, state="all")
            self.assertEqual((end["items"], end["total"]), ([], total))

            def walk(direction):                                                           # what "next range" / F8 calls
                visited, query = [], {}
                while len(visited) <= total:
                    step = get("impact-step/" + REQ, direction=direction, **query)
                    if step is None:
                        return visited
                    visited.append(step["anchor"]["id"])
                    query = {"anchor": step["anchor"]["id"]}
                return visited

            forward = walk(1)
            self.assertEqual((len(forward), set(forward)), (total, self.expected))        # past the first page, each once
            self.assertEqual(walk(-1), forward[::-1])


if __name__ == "__main__":
    unittest.main()
