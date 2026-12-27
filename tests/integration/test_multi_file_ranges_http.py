"""#56 / PRD-005: one requirement linked to many non-contiguous ranges across two files. Every range must be reachable through
the Workbench routes: the totals, the page boundary (100), going back a page and the set of files all have to agree."""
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
from multi_file_fixture import create_project, REQ, EXTRA


class MultiFileRanges(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = create_project(Path(temp.name) / "p")
        self.model = model_loader.load(self.root)
        original = next(t for t in self.model.by_kind["Trace"] if t["from"]["id"] == REQ and t["id"] != "TR-EXTRA"
                        and t["relation"] == "implemented_by")
        self.expected = {a["anchorId"] for a in original["anchors"]} | {f"ANC-EXTRA-{n:03d}" for n in range(EXTRA)}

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
