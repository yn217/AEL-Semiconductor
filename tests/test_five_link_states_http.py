"""#59 / PRD-008: unregistered, candidate, approved, invalidated (stale) and missing links are five different states on the same
project, over the routes the Workbench screen reads (review-traces for the confirmation dock, matrix for the matrix rows; the matrix route is only used by the screen for large projects,
which matrix_server forces here).
A stale approval must not count as approved, and a missing or unlinked requirement must not read as FAIL."""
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
import reviews
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[0]))
from integration.test_matrix_coverage_http import matrix_server

APPROVED, STALE, CANDIDATE, UNREGISTERED, MISSING = (
    "REQ-FIFO-001", "REQ-FIFO-002", "REQ-FIFO-003-A", "REQ-FIFO-003-B", "REQ-FIFO-003-C")


class FiveLinkStates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        model = model_loader.load(self.root)
        self.links = {t["from"]["id"]: t["id"] for t in model.by_kind["Trace"] if t["relation"] == "implemented_by"}
        for requirement in (APPROVED, STALE):
            model = model_loader.load(self.root)
            state = reviews.describe(model, model.records[self.links[requirement]])
            reviews.write(self.root, model, "/api/v1/reviews", dict(
                profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=self.links[requirement],
                targetDigest=state["targetDigest"], decision="approved", reason="fixture"))
        path, = (self.root / ".sael").rglob(STALE + ".json")                                # the requirement moves on after approval
        record = json.loads(path.read_text(encoding="utf-8"))
        record["title"] += " (revised)"
        path.write_text(json.dumps(record, ensure_ascii=False), "utf8")
        (self.root / ".sael" / "traces" / (self.links[UNREGISTERED] + ".json")).unlink()    # nothing registered
        anchor = model.records[self.links[MISSING]]["anchors"][0]["anchorId"]
        path, = (self.root / ".sael" / "anchors").rglob(anchor + ".json")                   # the linked text can no longer be found
        record = json.loads(path.read_text(encoding="utf-8"))
        record["locator"]["textHash"] = "0" * 64
        path.write_text(json.dumps(record), "utf8")
        self.anchor = anchor
        self.model = model_loader.load(self.root)

    def test_each_state_is_reported_separately_and_stale_or_missing_never_count_as_approved_or_fail(self):
        with matrix_server(self.model) as get:
            def page(state, requirement):
                return get("review-traces", state=state, relation="implemented_by", q=requirement, size=100)

            def ids(state, requirement):
                return {row["id"] for row in page(state, requirement)["items"] if row["from"]["id"] == requirement}

            expected = {APPROVED: "approved", STALE: "stale", CANDIDATE: "proposed", MISSING: "proposed"}
            for requirement, state in expected.items():
                for other in ("approved", "proposed", "stale", "rejected"):
                    with self.subTest(requirement=requirement, state=other):
                        self.assertEqual(ids(other, requirement), {self.links[requirement]} if other == state else set())
            for other in ("approved", "proposed", "stale", "rejected", "all"):
                self.assertEqual(ids(other, UNREGISTERED), set())                            # unregistered is not a candidate
            row, = [r for r in page("proposed", MISSING)["items"] if r["from"]["id"] == MISSING]
            self.assertIn(self.anchor, {a["anchorId"] for a in self.model.records[row["id"]]["anchors"]})
            self.assertNotIn(self.anchor, self.model.resolved)                              # missing: the range does not resolve
            self.assertIn(self.links[CANDIDATE], {t["id"] for t in self.model.by_kind["Trace"]})
            self.assertTrue({a["anchorId"] for a in self.model.records[self.links[CANDIDATE]]["anchors"]} <= self.model.resolved)

            data = get("matrix")
            by_requirement = {}
            for row in data["items"]:
                by_requirement.setdefault(row["req"]["id"], []).append(row)
            for requirement in (APPROVED, STALE, CANDIDATE, UNREGISTERED, MISSING):
                rows = by_requirement[requirement]
                self.assertTrue(rows)
                for row in rows:
                    with self.subTest(matrix=requirement):
                        self.assertEqual("範囲未解決" in row["flags"], requirement == MISSING, row["flags"])   # only the missing one
                        self.assertEqual("RTL 不足" in row["flags"], requirement != APPROVED, row["flags"])    # old approval does not count
                        self.assertEqual(bool(row["counts"].get("rtl")), requirement == APPROVED, row["counts"])
                        self.assertNotIn("FAIL 記録", row["flags"])                                            # no run: never FAIL


if __name__ == "__main__":
    unittest.main()
