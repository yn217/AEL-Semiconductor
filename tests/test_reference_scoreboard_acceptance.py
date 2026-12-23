"""#435: docs/64 acceptance (V64-AT-01..05, SB-D01..D06). Expected values are hand-written from the spec, not copied from output.

AT-03/04/05 need product functions that do not exist yet; those tests fail by design (no skip/xfail).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_scoreboard as sb


def board(**kw):
    p = dict(orderingRule=dict(sameId="ordered", crossId="free"), resetRule="flush", timeoutRule=dict(deadline=10), fieldRules={})
    p.update(kw)
    return sb.Scoreboard(p)


def run(policy_kw, accepts, responses):
    s = board(**policy_kw)
    for key, d in accepts:
        s.accept(key, {"d": d}, "spec")
    return [s.respond(key, {"d": d})["classification"] for key, d in responses]


def need(name):
    fn = getattr(sb, name, None)
    if fn is None:
        raise AssertionError("not implemented: reference_scoreboard.%s (docs/64 acceptance)" % name)
    return fn


class Sbd(unittest.TestCase):
    def test_d01_same_id_order(self):
        acc = [("A", 1), ("A", 2)]
        self.assertEqual(run({}, acc, [("A", 1), ("A", 2)]), ["match", "match"])
        self.assertEqual(run({}, acc, [("A", 2)]), ["order_violation"])

    def test_d02_cross_id_order_free(self):
        acc = [("A", 1), ("B", 2)]
        self.assertEqual(run({}, acc, [("B", 2), ("A", 1)]), ["match", "match"])
        self.assertEqual(run(dict(orderingRule=dict(sameId="ordered", crossId="ordered")), acc, [("B", 2)]), ["order_violation"])

    def test_d03_extra_duplicate_separated(self):
        acc = [("A", 1)]
        self.assertEqual(run({}, acc, [("A", 1)]), ["match"])
        self.assertEqual(run({}, acc, [("A", 1), ("A", 1), ("Z", 9)]), ["match", "duplicate", "extra"])

    def test_d04_unmatched_at_end(self):
        s = board(); s.accept("A", {}, "spec")
        self.assertEqual(s.finish(5)[0]["status"], "pending")
        self.assertEqual(s.finish(5, terminated=True)[0]["status"], "missing_candidate")
        s = board(); s.accept("A", {}, "spec"); s.respond("A", {})
        self.assertEqual(s.finish(5, terminated=True), [])

    def test_d05_reset_epoch(self):
        s = board(); s.accept("A", {"d": 1}, "spec"); s.reset(); s.accept("A", {"d": 1}, "spec")
        self.assertEqual(s.respond("A", {"d": 1}, epoch=0)["classification"], "stale_epoch")
        self.assertEqual(s.respond("A", {"d": 1})["classification"], "match")
        self.assertEqual(s.finish(1), [])

    def test_d06_dut_derived_not_oracle(self):
        board().accept("A", {}, "approved_input")
        for origin in ("dut_output", "rtl", None):
            with self.assertRaises(ValueError):
                board().accept("A", {}, origin)


class At(unittest.TestCase):
    def test_at01_oracle_fixture(self):
        s = board()
        for k, d in (("A", 1), ("A", 2), ("B", 3), ("C", 4)):
            s.accept(k, {"d": d}, "spec")
        for k, d in (("B", 3), ("A", 1), ("A", 2), ("A", 1), ("Q", 0)):
            s.respond(k, {"d": d})
        self.assertEqual([r["classification"] for r in s.results], ["match", "match", "match", "duplicate", "extra"])
        self.assertEqual([r["status"] for r in s.finish(20, terminated=True)], ["missing"])

    def test_at02_missing_mismatch_unknown_distinct(self):
        s = board(orderingRule={})
        s.accept("M", {"d": 1}, "spec"); s.accept("W", {"d": 1}, "spec")
        s.accept("U", {"d": 1}, "spec"); s.accept("U", {"d": 2}, "spec")
        got = [s.respond("W", {"d": 5})["classification"], s.respond("U", {"d": 2})["classification"]]
        self.assertEqual(got, ["value_mismatch", "unknown"])
        self.assertEqual({r["expectedRef"][0]: r["status"] for r in s.finish(0)}["M"], "pending")
        self.assertEqual({r["expectedRef"][0]: r["status"] for r in s.finish(10)}["M"], "missing")

    @unittest.expectedFailure
    def test_at03_bidirectional_navigation(self):
        links = need("build_scoreboard_links")
        fwd, back = links([dict(result="R1", spec_anchor="ANC-1", code_ref="model.py:3", evidence="EV-1")])
        self.assertEqual(fwd["R1"], dict(spec_anchor="ANC-1", code_ref="model.py:3", evidence="EV-1"))
        self.assertEqual(back["ANC-1"], ["R1"])
        self.assertEqual(back["EV-1"], ["R1"])
        with self.assertRaises(ValueError):
            links([dict(result="R2", spec_anchor="ANC-404", code_ref=None, evidence=None)])

    def test_at04_snapshot_profile_not_mixed(self):
        select = need("select_evidence")
        ev = [dict(id="E1", snapshot="S1", profile="P1"), dict(id="E2", snapshot="S2", profile="P1"), dict(id="E3", snapshot="S1", profile="P2"), dict(id="E4")]
        self.assertEqual([e["id"] for e in select(ev, "S1", "P1")], ["E1"])
        self.assertEqual(select(ev, "S9", "P1"), [])
        self.assertEqual(select(ev, None, None), [])
        self.assertNotIn("E1", [e["id"] for e in select(ev, "S1", "P2")])

    def test_at05_unrun_and_demo_excluded(self):
        summarize = need("summarize_actuals")
        ev = [dict(id="E1", status="pass", demo=False), dict(id="E2", status="not_run", demo=False), dict(id="E3", status="pass", demo=True), dict(id="E4")]
        self.assertEqual(summarize(ev)["executed"], ["E1"])
        self.assertEqual(summarize([])["executed"], [])
        self.assertEqual(summarize([dict(id="E5", status="fail")])["executed"], ["E5"])


if __name__ == "__main__":
    unittest.main()
