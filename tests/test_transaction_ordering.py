import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transaction_ordering import analyze


def ev(seq, kind, id=None, **k):
    return {"seq": seq, "kind": kind, "id": id, **k}


def kinds(r):
    return [f["kind"] for f in r["findings"]]


C = {"snapshot": "s1", "profile": "p", "outstandingLimit": 4,
     "simultaneousRule": "complete-first", "resetRule": "flush",
     "orderingRules": [{"scope": "same-id", "relation": "in-order"},
                       {"scope": "different-id", "relation": "free"}]}


class T(unittest.TestCase):
    def test_d01_same_id_reverse(self):
        r = analyze(C, [ev(1, "accept", "A"), ev(2, "accept", "A"),
                        ev(3, "complete", "A", acceptSequence=2)])
        self.assertIn("same-id-order-violation", kinds(r))

    def test_d02_diff_id_reverse_legal(self):
        r = analyze(C, [ev(1, "accept", "A"), ev(2, "accept", "B"),
                        ev(3, "complete", "B"), ev(4, "complete", "A")])
        self.assertEqual(kinds(r), [])
        self.assertEqual(r["outstandingSet"], [])

    def test_diff_id_reverse_in_order_rule(self):
        c = {**C, "orderingRules": [{"scope": "different-id", "relation": "in-order"},
                                    {"scope": "same-id", "relation": "in-order"}]}
        r = analyze(c, [ev(1, "accept", "A"), ev(2, "accept", "B"), ev(3, "complete", "B")])
        self.assertEqual(kinds(r), ["different-id-order-violation"])

    def test_d03_duplicate_and_extra(self):
        r = analyze(C, [ev(1, "accept", "A"), ev(2, "complete", "A"),
                        ev(3, "complete", "A"), ev(4, "complete", "Z")])
        self.assertEqual(kinds(r), ["duplicate-response", "extra-response"])

    def test_d04_reset_flush_and_undefined(self):
        evs = [ev(1, "accept", "A"), ev(2, "reset"), ev(3, "complete", "A")]
        self.assertEqual(kinds(analyze(C, evs)), ["stale-response-after-flush"])
        r = analyze({**C, "resetRule": None}, evs)
        self.assertIn("unknown", kinds(r))
        self.assertNotIn("stale-response-after-flush", kinds(r))
        self.assertEqual(kinds(analyze({**C, "resetRule": "retain"}, evs)), [])

    def test_d05_boundary_outstanding(self):
        evs = [ev(1, "accept", "A"), ev(2, "accept", "B"), ev(2, "complete", "A")]
        r = analyze({**C, "outstandingLimit": 1}, evs)
        self.assertEqual([o["count"] for o in r["outstanding"]], [1, 2, 1])
        self.assertTrue(all(o["known"] for o in r["outstanding"]))
        r = analyze({**C, "simultaneousRule": None}, evs)
        self.assertFalse(r["outstanding"][1]["known"])
        self.assertIn("unknown", kinds(r))

    def test_undefined_rules_are_unknown(self):
        c = {"snapshot": "s", "profile": "p"}
        r = analyze(c, [ev(1, "accept", "A"), ev(2, "accept", "B"), ev(3, "complete", "B")])
        self.assertEqual(kinds(r), ["unknown"])
        r = analyze(c, [ev(1, "accept", "A"), ev(2, "weird", "A")])
        self.assertEqual(kinds(r), ["unknown"])

    def test_limit_and_id_reuse(self):
        r = analyze({**C, "outstandingLimit": 1}, [ev(1, "accept", "A"), ev(2, "accept", "B")])
        self.assertEqual(kinds(r), ["outstanding-exceeded"])
        r = analyze(C, [ev(1, "accept", "A"), ev(2, "complete", "A"), ev(3, "accept", "A")])
        self.assertEqual([t["epoch"] for t in r["instances"]], [0, 1])
        self.assertEqual(len(r["outstandingSet"]), 1)


unittest.main()
