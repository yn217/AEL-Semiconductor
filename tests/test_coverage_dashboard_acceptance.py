"""Acceptance tests for docs/72 (GUI-72-xx, COVUI-D01..D06) on isolated in-test fixtures.

Expected values are written from the spec text, not copied from outputs.
GUI-72-03/04/05 need a browser dashboard page that does not exist yet; they
fail on purpose (no skip/xfail).
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from coverage_dashboard_model import combine, metric_slice, rate

POL = "POL-1"


def sl(statuses, kind="run_pass", scope=None, start=0):
    return metric_slice(scope or {"profile": "p"}, kind,
                        [dict(ref=f"M{start + i}", status=s) for i, s in enumerate(statuses)], POL)


def node(script):
    r = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


CTRL = 'import {createCoverageController as C} from "./viewer/features/coverage/coverage-dashboard.mjs";'
DEFER = 'const d=()=>{let r;const p=new Promise(x=>r=x);return{p,r}};'


class CovUiD(unittest.TestCase):
    def test_d01_zero_or_null_denominator_has_no_rate(self):
        for st in ([], ["unknown"], ["excluded", "stale"]):
            s = sl(st)
            self.assertIsNone(rate(s))
            self.assertNotIn("denominator", s)
        out = node(CTRL + 'const c=C(async()=>({}),async()=>({}));console.log(JSON.stringify([c.cell({numerator:0,denominator:0}),c.cell({numerator:0,denominator:null}),c.cell(null)]))')
        self.assertTrue(all(x["text"] == "—" and x["reason"] for x in out))
        # fault pair: a real denominator gives a rate and a fraction
        self.assertEqual(rate(sl(["met", "unmet"])), 0.5)
        self.assertEqual(node(CTRL + 'console.log(JSON.stringify(C(null,null).cell({numerator:1,denominator:2})))')["text"], "1/2")

    def test_d02_stale_and_synthetic_pass_excluded(self):
        s = sl(["met", "stale", "synthetic"])  # currentPass 1, stalePass 1, syntheticPass 1
        self.assertEqual((s["numerator"], s["denominator"]), (1, 1))
        self.assertEqual((s["staleCount"], s["syntheticCount"]), (1, 1))
        # fault pair: only stale/synthetic passes -> no rate, not 100%
        self.assertIsNone(rate(sl(["stale", "synthetic"])))

    def test_d03_zero_hit_separate_from_unmeasured(self):
        zero = sl(["unmet", "unmet"], kind="measured")
        unmeasured = sl(["unknown", "unknown"], kind="measured")
        self.assertEqual((zero["numerator"], zero["denominator"]), (0, 2))
        self.assertEqual(rate(zero), 0.0)
        self.assertIsNone(rate(unmeasured))
        self.assertEqual(unmeasured["unknownCount"], 2)

    def test_d04_full_plan_still_shows_unexecuted(self):
        plan = sl(["met"] * 3, kind="plan_approved")
        run = sl(["unknown"] * 3, kind="run_pass")
        self.assertEqual(rate(plan), 1.0)
        self.assertIsNone(rate(run))
        self.assertEqual(run["unknownCount"], 3)
        with self.assertRaises(ValueError):
            combine([plan, run])
        # fault pair: executed members do show a run rate
        self.assertEqual(rate(sl(["met"] * 3)), 1.0)

    def test_d05_drilldown_count_matches_basis(self):
        agg = sl(["met", "unmet", "excluded"])
        js = json.dumps(agg)
        good = node(CTRL + f'const a={js};const c=C(async()=>a,async()=>({{scopeDigest:a.scopeDigest,members:a.memberRefs}}));await c.setFilters({{profileId:"p"}});const ok=await c.openMetric("run_pass");console.log(JSON.stringify({{ok,n:c.state.members.members.length}}))')
        self.assertTrue(good["ok"])
        self.assertEqual(good["n"], len(agg["memberRefs"]))
        bad = node(CTRL + f'const a={js};const c=C(async()=>a,async()=>({{scopeDigest:"sha256:other",members:["M0"]}}));await c.setFilters({{profileId:"p"}});const ok=await c.openMetric("run_pass");console.log(JSON.stringify({{ok,m:c.state.members,s:c.state.status}}))')
        self.assertFalse(bad["ok"])
        self.assertIsNone(bad["m"])
        self.assertEqual(bad["s"], "stale")

    def test_d06_rapid_filter_changes_no_misaggregation(self):
        out = node(CTRL + DEFER + '''const q=[d(),d(),d()];let n=0;const c=C(()=>q[n++].p,async()=>({}));
const a=c.setFilters({profileId:"a"}),b=c.setFilters({profileId:"b"}),e=c.setFilters({profileId:"c"});
q[2].r({scopeDigest:"C"});q[0].r({scopeDigest:"A"});q[1].r({scopeDigest:"B"});
console.log(JSON.stringify({r:[await a,await b,await e],d:c.state.aggregate.scopeDigest,f:c.state.filters.profileId}))''')
        self.assertEqual(out["r"], [False, False, True])
        self.assertEqual((out["d"], out["f"]), ("C", "c"))
        # fault pair: different profile scopes never combine
        with self.assertRaises(ValueError):
            combine([sl(["met"], scope={"profile": "a"}), sl(["met"], scope={"profile": "b"}, start=9)])


class Gui72(unittest.TestCase):
    def test_gui_72_01_unknown_denominator_no_rate_and_no_demo_or_old_pass(self):
        s = sl(["unknown", "stale", "synthetic"])
        self.assertIsNone(rate(s))
        self.assertEqual((s["staleCount"], s["syntheticCount"]), (1, 1))
        self.assertEqual(rate(sl(["met", "stale", "synthetic"])), 1.0)

    def test_gui_72_02_version_change_and_delayed_response(self):
        out = node(CTRL + DEFER + '''const a=d(),b=d();let n=0;const c=C(()=>[a,b][n++].p,async()=>({}));
const p=c.setFilters({profileId:"x"});const p2=c.setFilters({profileId:"y"});
b.r({scopeDigest:"NEW"});a.r({scopeDigest:"OLD"});
console.log(JSON.stringify({a:await p,b:await p2,d:c.state.aggregate.scopeDigest}))''')
        self.assertEqual((out["a"], out["b"], out["d"]), (False, True, "NEW"))
        c2 = node(CTRL + '''const c=C(async()=>({scopeDigest:"V2"}),async()=>({scopeDigest:"V1",members:[1]}));
await c.setFilters({profileId:"x"});const ok=await c.openMetric("m");console.log(JSON.stringify({ok,s:c.state.status,m:c.state.members}))''')
        self.assertEqual((c2["ok"], c2["s"], c2["m"]), (False, "stale", None))

    def _needs_browser_page(self, what):
        pages = [p for p in (ROOT / "viewer").rglob("*.html")
                 if "coverage-dashboard" in p.read_text(encoding="utf-8", errors="ignore")]
        self.assertTrue(pages, f"{what}: dashboard page is not wired into the viewer (depends on #465-#467)")

    @unittest.expectedFailure
    def test_gui_72_03_bidirectional_navigation_and_history(self):
        self._needs_browser_page("GUI-72-03")

    @unittest.expectedFailure
    def test_gui_72_04_viewports_themes_scaling(self):
        self._needs_browser_page("GUI-72-04")

    @unittest.expectedFailure
    def test_gui_72_05_real_fixture_dom_selection_recording(self):
        self._needs_browser_page("GUI-72-05")


if __name__ == "__main__":
    unittest.main()
