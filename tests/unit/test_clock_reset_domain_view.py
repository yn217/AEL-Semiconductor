"""#318 docs/40 8.4 GUI wiring: snapshot-pinned domain matrix view; nothing unstated is inferred."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import clock_reset_view as cv
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from unit.test_clock_reset_domain_model import GOOD

S, P = "S1", "default"


def rec(kind, **over):
    r = dict(GOOD[kind])
    r.update(over)
    return r


def crossing(rid="CI-1", src="clk_a", dst="clk_b", **over):
    return rec("CrossingIntent", id=rid, sourceEndpoint={"clockRef": src} if src else "a.q",
               destinationEndpoint={"clockRef": dst} if dst else "b.d", **over)


def view(records, s=S, p=P):
    return cv.read_view(s, p, records)


class ReadView(unittest.TestCase):
    def test_same_clock_names_in_different_instances_do_not_share_relations(self):
        other = ['top', 'other']
        v = view([rec('ClockDomain'), rec('ClockDomain', id='CD-2', instancePath=other),
                  rec('ClockRelation', relation='async'), crossing(),
                  crossing('CI-2', instancePath=other)])
        by_id = {c['id']: c for c in v['crossings']}
        self.assertEqual(by_id['CI-1']['sourceClock'], 'top::clk_a')
        self.assertEqual(by_id['CI-2']['sourceClock'], 'top/other::clk_a')
        self.assertEqual(by_id['CI-1']['relation'], 'async')
        self.assertEqual(by_id['CI-2']['relation'], 'unknown')

    def test_mode_dependent_relations_do_not_become_one_global_relation(self):
        v = view([rec('ClockDomain'), rec('ClockRelation', id='CR-1', mode='func', relation='sync'),
                  rec('ClockRelation', id='CR-2', mode='test', relation='async'), crossing()])
        self.assertEqual(v['crossings'][0]['relation'], 'unknown')
        cell = next(c for c in v['cells'] if c['source'] == 'clk_a' and c['dest'] == 'clk_b')
        self.assertEqual(cell['modeRelations'], dict(func='sync', test='async'))

    def test_matrix_cell_crossing_and_links(self):
        v = view([rec("ClockDomain"), rec("ClockRelation", relation="async"),
                  crossing(anchors=[{"anchorId": "ANC-1"}])])
        self.assertEqual(v["status"], "ok")
        self.assertEqual(v["cells"][0]["relation"], "async")
        self.assertEqual(v["cells"][0]["crossingIds"], ["CI-1"])
        c = v["crossings"][0]
        self.assertEqual(c["relation"], "async")
        self.assertEqual(c["instancePath"], ["top"])
        self.assertEqual(c["links"], dict(circuit=None, declaration="SDC-1", source="ANC-1", evidence=None))

    def test_relation_not_stated_is_unknown(self):
        v = view([rec("ClockDomain"), crossing()])
        self.assertEqual(v["cells"][0]["relation"], "unknown")
        self.assertIn("relation-unknown", v["cells"][0]["findingCodes"])
        v = view([rec("ClockRelation")])
        self.assertEqual(v["cells"][0]["relation"], "unknown")

    def test_crossing_without_clock_is_unassigned_not_guessed(self):
        v = view([rec("ClockDomain"), crossing(src=None, dst=None)])
        self.assertEqual((v["cells"], v["crossings"]), ([], []))
        self.assertEqual(v["unassigned"][0]["sourceClock"], None)

    def test_undeclared_links_are_null(self):
        v = view([crossing()])
        links = v["crossings"][0]["links"]
        self.assertEqual((links["declaration"], links["source"], links["evidence"]), (None, None, None))

    def test_different_domain_crossing_is_directional(self):
        v = view([crossing(), crossing("CI-2", src="clk_b", dst="clk_a")])
        self.assertEqual(sorted(c["key"] if "key" in c else f'{c["source"]}->{c["dest"]}' for c in v["cells"]),
                         ["clk_a->clk_b", "clk_b->clk_a"])

    def test_other_snapshot_or_profile_is_rejected(self):
        recs = [rec("ClockDomain")]
        for v in (view(recs, s="S2"), view(recs, p="gate")):
            self.assertEqual(v["status"], "unknown")
            self.assertEqual(v["findings"][0]["code"], "rejected")

    def test_empty_and_unusable_records_are_unknown(self):
        self.assertEqual(view([])["status"], "unknown")
        self.assertEqual(view([None, {"kind": "ClockDomain"}, "x"])["status"], "unknown")

    def test_same_mode_conflicting_relations_are_unknown_with_finding(self):
        for order in (("sync", "async"), ("async", "sync")):
            v = view([rec("ClockDomain"), rec("ClockRelation", id="CR-1", relation=order[0]),
                      rec("ClockRelation", id="CR-2", relation=order[1]), crossing()])
            self.assertEqual(v["crossings"][0]["relation"], "unknown")
            cell = next(c for c in v["cells"] if c["source"] == "clk_a" and c["dest"] == "clk_b")
            self.assertEqual(cell["modeRelations"], dict(func="unknown"))
            self.assertIn("relation-conflict", cell["findingCodes"])
            self.assertEqual([f["code"] for f in v["findings"]], ["relation-conflict"])

    def test_undefined_relation_value_is_unknown(self):
        v = view([rec("ClockDomain"), rec("ClockRelation", relation="maybe")])
        self.assertEqual(v["cells"][0]["relation"], "unknown")

    def test_view_is_json_serializable(self):
        json.dumps(view([rec("ClockDomain"), rec("ClockRelation"), crossing()]))


class Wiring(unittest.TestCase):
    def test_openapi_documents_route_served_by_serve(self):
        spec = json.loads((ROOT / "contracts/api/openapi.json").read_text(encoding="utf-8"))
        self.assertIn("/api/clock-reset-domain/{snapshot}", spec["paths"])
        self.assertIn("/api/clock-reset-domain/", (ROOT / "src/sael/server/app.py").read_text(encoding="utf-8"))

    def test_app_wires_viewer_module_which_calls_the_api(self):
        app = (ROOT / "viewer/app/app.js").read_text(encoding="utf-8")
        self.assertIn("features/contracts/clock-reset-domain.mjs", app)
        self.assertIn("setupClockResetDomain", app)
        self.assertIn("sael:source-jump", app)
        mod = (ROOT / "viewer/features/contracts/clock-reset-domain.mjs").read_text(encoding="utf-8")
        self.assertIn("/api/clock-reset-domain/", mod)

    def test_node_viewer_test(self):
        r = subprocess.run(["node", str(ROOT / "tests/clock_reset_domain_view.test.mjs")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
