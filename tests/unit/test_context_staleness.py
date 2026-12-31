import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ai_context_management import collect_context
from context_staleness import dependency_record, evaluate


def u(uid, art, layer="terms", **kw):
    return dict({"unitId": uid, "artifactId": art, "span": [0, 1], "rawDigest": "d" + uid,
                 "sourceLayer": layer, "tokens": 5}, **kw)


def build(units_by_target):
    recs = []
    for cid, units in units_by_target.items():
        m = collect_context([cid], units, token_budget=100, search_queries=["q"])["manifests"][0]
        m["searchScope"] = sorted({u["artifactId"] for u in units})
        m["usedLogIds"] = ["log-" + cid]
        recs.append(dependency_record(cid, m, {"log-" + cid: "v1"}))
    return recs


def current(units):
    return {x["unitId"]: {"rawDigest": x["rawDigest"], "artifactId": x["artifactId"]} for x in units}


class StalenessTest(unittest.TestCase):
    def setUp(self):
        self.a = [u("a1", "A"), u("a2", "A")]
        self.b = [u("b1", "B")]
        self.recs = build({"CA": self.a, "CB": self.b})
        self.logs = {"log-CA": "v1", "log-CB": "v1"}

    def test_control_all_current(self):
        r = evaluate(self.recs, current(self.a + self.b), self.logs)
        self.assertEqual({k: v["state"] for k, v in r.items()}, {"CA": "current", "CB": "current"})

    def test_input_change_affects_only_dependent(self):
        changed = [dict(self.a[0], rawDigest="new"), self.a[1]]
        r = evaluate(self.recs, current(changed + self.b), self.logs)
        self.assertEqual(r["CA"]["state"], "stale")
        self.assertEqual(r["CB"]["state"], "current")

    def test_log_version_change_affects_only_dependent(self):
        r = evaluate(self.recs, current(self.a + self.b), {"log-CA": "v1", "log-CB": "v2"})
        self.assertEqual((r["CA"]["state"], r["CB"]["state"]), ("current", "stale"))

    def test_removed_unit_and_log_are_stale(self):
        r = evaluate(self.recs, current(self.a[:1] + self.b), {"log-CB": "v1"})
        self.assertEqual(r["CA"]["state"], "stale")
        self.assertEqual(len(r["CA"]["reasons"]), 2)

    def test_new_unit_in_search_scope_is_unknown_not_current(self):
        new = u("a3", "A")
        r = evaluate(self.recs, current(self.a + self.b + [new]), self.logs)
        self.assertEqual((r["CA"]["state"], r["CB"]["state"]), ("unknown", "current"))

    def test_unrelated_info_not_stored(self):
        rec = self.recs[0]
        self.assertEqual(set(rec["units"]), {"a1", "a2"})
        self.assertEqual(rec["searchScope"], ["A"])
        self.assertNotIn("b1", str(rec))

    def test_missing_digest_is_unknown(self):
        recs = build({"CX": [u("x", "X", rawDigest=None)]})
        r = evaluate(recs, {"x": {"rawDigest": "z", "artifactId": "X"}}, {"log-CX": "v1"})
        self.assertEqual(r["CX"]["state"], "unknown")

    def test_moved_unit_and_unversioned_log_do_not_appear_current(self):
        units = current(self.a + self.b)
        units["a1"]["artifactId"] = "OTHER"
        r = evaluate(self.recs, units, dict(self.logs, **{"log-CB": None}))
        self.assertEqual(r["CA"]["state"], "stale")
        self.assertEqual(r["CB"]["state"], "unknown")

    def test_unrelated_logs_and_blank_versions(self):
        m = dict(providedUnits=[], searchQueries=["q"], searchScope=["A"], usedLogIds=["used"])
        rec = dependency_record("C", m, {"used": "", "private": "secret"})
        self.assertEqual(rec["logs"], {"used": ""})
        self.assertEqual(evaluate([rec], {}, {"used": ""})["C"]["state"], "unknown")
        self.assertEqual(evaluate([rec], {"new": {"artifactId": "A", "rawDigest": "d"}},
                                  {"used": ""})["C"]["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
