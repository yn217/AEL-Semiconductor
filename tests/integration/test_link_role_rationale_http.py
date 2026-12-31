"""#57 / PRD-006: acceptance, state update, output and prohibition links of one requirement, two of them on the same range.
The routes behind the dock and the reason dialog must give back each link's own role and rationale from the source trace,
and a link without a rationale cannot be loaded at all (so it can never be shown with a borrowed one)."""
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
import serve
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration.test_matrix_coverage_http import matrix_server

REQ = "REQ-FIFO-003-B"
SHARED = "ANC-RTL-WR-PTR"
ROLES = {"acceptance": "ANC-RTL-WR-ACCEPT", "state_update": SHARED, "prohibition": SHARED, "output": "ANC-RTL-RD-DATA"}


class RoleAndRationale(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(ROOT / "examples" / "sync_fifo", Path(temp.name) / "p", ignore=shutil.ignore_patterns(".sael-cache"))
        for path in (self.root / ".sael" / "traces").glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if record["from"]["id"] == REQ and record["relation"] == "implemented_by":
                path.unlink()
        for role, anchor in ROLES.items():
            self.write_trace(role, anchor, rationale=f"why {role}: 理由")
        self.model = model_loader.load(self.root)

    def write_trace(self, role, anchor, **extra):
        key = "TR-ROLE-" + role.upper().replace("_", "-")
        record = dict(schemaVersion=1, id=key, title=key, revision=1, lifecycle="draft", owner="fixture", kind="Trace",
                      **{"from": {"id": REQ}, "to": {"id": "ART-RTL"}}, relation="implemented_by",
                      anchors=[dict(anchorId=anchor, role=role, order=0)], role="trace-" + role, scope=["default"], origin="manual", **extra)
        (self.root / ".sael" / "traces" / (key + ".json")).write_text(json.dumps(record, ensure_ascii=False), "utf8")
        return key

    def expected(self, anchor):
        return {("TR-ROLE-" + role.upper().replace("_", "-"), role, f"why {role}: 理由") for role, a in ROLES.items() if a == anchor}

    def test_each_link_keeps_its_own_role_and_rationale_on_every_route(self):
        everything = sorted(row for a in set(ROLES.values()) for row in self.expected(a))
        with matrix_server(self.model) as get:                                             # large-project routes
            page = get("trace-dock/" + REQ, start=0, state="all")
            self.assertEqual((page["total"], sorted((i["trace"]["id"], i["ref"]["role"], i["trace"]["rationale"]) for i in page["items"])),
                             (len(ROLES), everything))
            impact = get("impact/" + REQ, start=0)
            for target in impact["targets"]:
                anchor = target["anchor"]["id"]
                self.assertEqual(target["roleCounts"], {role: sum(1 for _, r, _ in self.expected(anchor) if r == role)
                    for _, role, _ in self.expected(anchor)})
            for anchor in set(ROLES.values()):
                with self.subTest(anchor=anchor):
                    data = get("impact-reasons/" + REQ, anchor=anchor, start=0)
                    self.assertEqual((data["total"], sorted((r["t"]["id"], r["ref"]["role"], r["t"]["rationale"]) for r in data["items"])),
                                     (len(self.expected(anchor)), sorted(self.expected(anchor))))
        self.assertEqual(len(self.expected(SHARED)), 2)                                    # the shared range really carries two
        rows = [r for r in serve.display_records(self.model) if r["kind"] == "Trace" and r["from"]["id"] == REQ
                and r["relation"] == "implemented_by"]                                     # small projects build the dialog from these
        self.assertEqual(sorted((r["id"], ref["role"], r["rationale"]) for r in rows for ref in r["anchors"]), everything)

    def test_a_link_without_a_rationale_is_rejected_not_shown(self):
        key = self.write_trace("acceptance", ROLES["acceptance"])                          # same file, no rationale
        model = model_loader.load(self.root)
        self.assertNotIn(key, {t["id"] for t in model.by_kind["Trace"]})
        self.assertTrue(model.fatal)                                                       # the whole project is refused
        self.assertTrue(any("rationale" in d["message"] for d in model.diagnostics), [d["message"] for d in model.diagnostics][:5])

if __name__ == "__main__":
    unittest.main()
