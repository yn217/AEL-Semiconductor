from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import expression_split as es


class SplitTest(unittest.TestCase):
    def test_bool_unknown_separate(self):
        self.assertEqual([c["kind"] for c in es.bool_split()], ["false", "true", "unknown"])
        self.assertIsNone(es.bool_split()[2]["value"])

    def test_integer_boundaries(self):
        r = es.integer_split(5, 0, 10)
        self.assertEqual(r["points"], [4, 5, 6])
        self.assertEqual([x["kind"] for x in r["ranges"]], ["below", "at", "above"])
        edge = es.integer_split(0, 0, 10)
        self.assertEqual(edge["points"], [0, 1])
        self.assertEqual([x["kind"] for x in edge["ranges"]], ["at", "above"])
        out = es.integer_split(20, 0, 10)
        self.assertFalse(out["kContained"])
        self.assertEqual(out["points"], [])
        self.assertEqual((out["ranges"][0]["lower"], out["ranges"][0]["upper"]), (0, 10))
        with self.assertRaises(ValueError):
            es.integer_split(1, 5, 0)
        with self.assertRaises(ValueError):
            es.integer_split("1", 0, 2)

    def test_enum(self):
        self.assertEqual(len(es.enum_split(["A", "B", "C"])), 3)
        with self.assertRaises(ValueError):
            es.enum_split(["A", "A"])

    def test_exhaustive_and_exclusive_independent(self):
        axes = dict(x=["lo", "hi"], y=[0, 1])
        hole = es.cross_check(axes, dict(r1=dict(x={"lo"}), r2=dict(x={"hi"}, y={0})))
        self.assertFalse(hole["exhaustive"])
        self.assertTrue(hole["exclusive"])
        over = es.cross_check(axes, dict(r1=dict(x={"lo", "hi"}), r2=dict(y={0})))
        self.assertTrue(over["exhaustive"])
        self.assertFalse(over["exclusive"])
        ok = es.cross_check(axes, dict(r1=dict(x={"lo"}), r2=dict(x={"hi"})))
        self.assertTrue(ok["exhaustive"] and ok["exclusive"])

    def test_cross_limit_not_success(self):
        axes = {"a": list(range(1000)), "b": list(range(1000))}
        r = es.cross_check(axes, {})
        self.assertEqual((r["status"], r["exhaustive"], r["exclusive"]), ("limit", "unknown", "unknown"))

    def test_simultaneous_updates_use_pre(self):
        pre = dict(a=1, b=2)
        r = es.apply_updates(pre, [dict(id="u1", target="a", expr=lambda s: s["b"]),
                                   dict(id="u2", target="b", expr=lambda s: s["a"])])
        self.assertEqual(r["post"], dict(a=2, b=1))
        self.assertEqual(pre, dict(a=1, b=2))

    def test_conflicting_write_undefined(self):
        ups = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: 2)]
        r = es.apply_updates(dict(q=0), ups)
        self.assertEqual(r["post"]["q"], es.UNDEFINED)
        self.assertEqual(r["conflicts"][0]["writers"], ["u1", "u2"])
        self.assertEqual(es.apply_updates(dict(q=0), ups, dict(q="u2"))["post"]["q"], 2)
        same = [dict(id="u1", target="q", expr=lambda s: 1), dict(id="u2", target="q", expr=lambda s: 1)]
        self.assertEqual(es.apply_updates(dict(q=0), same)["post"]["q"], 1)

    def test_no_cross_domain_interpolation(self):
        s = {0: 5, 10: 7}
        self.assertEqual(es.sample_at(s, "clk_a", 0, "clk_a")["value"], 5)
        self.assertEqual(es.sample_at(s, "clk_a", 5, "clk_a")["status"], "unknown")
        self.assertEqual(es.sample_at(s, "clk_a", 0, "clk_b")["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
