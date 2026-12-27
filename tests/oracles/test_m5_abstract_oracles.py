"""Abstract oracles for L2 MSHR / NoC credit vs ip-oracle-scenarios MS-01..06, NC-01..08 and spec tables.

Spec-derived models only; not run against RTL (no simulator here) and not the independent human review.
"""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(rel):
    spec = importlib.util.spec_from_file_location(Path(rel).stem, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = load("examples/l2_mshr/oracles/l2_mshr_oracle.py")
N = load("examples/noc_credit/oracles/noc_credit_oracle.py")


def ent(line, st="WAIT_REFILL", w=("A",), sent=True):
    return {"st": st, "line": line, "w": list(w), "sent": sent}


def free():
    return {"st": "FREE", "line": None, "w": [], "sent": False}


class MshrTest(unittest.TestCase):
    def test_ms01_overallocate(self):
        pre = [ent(i) for i in range(4)]
        post, r = M.step(pre, req=(9, "X"))
        self.assertEqual(r["req"][0], "stall")
        self.assertEqual(post, pre)

    def test_ms02_merge_without_free(self):
        pre = [ent(i) for i in range(4)]
        post, r = M.step(pre, req=(2, "B"))
        self.assertEqual(r["req"], ("merge", 2))
        self.assertEqual(post[2]["w"], ["A", "B"])
        self.assertEqual([e["sent"] for e in post], [True] * 4)

    def test_ms03_full_waiters_no_duplicate(self):
        pre = [ent(1, w=("A", "B")), free(), free(), free()]
        post, r = M.step(pre, req=(1, "C"))
        self.assertEqual(r["req"][0], "stall")
        self.assertEqual(sum(e["line"] == 1 for e in post), 1)

    def test_ms04_merge_and_refill_same_edge(self):
        pre = [ent(1), free(), free(), free()]
        post, r = M.step(pre, req=(1, "B"), refill=0)
        self.assertEqual((post[0]["st"], post[0]["w"]), ("RESPOND", ["A", "B"]))

    def test_ms05_same_edge_reuse(self):
        pre = [ent(0, "RESPOND"), ent(1), ent(2), ent(3)]
        post, r = M.step(pre, req=(9, "X"), resp_entry=0)
        self.assertEqual(r["req"][0], "stall")
        self.assertEqual(post[0]["st"], "FREE")

    def test_ms06_respond_same_line(self):
        pre = [ent(0, "RESPOND"), free(), free(), free()]
        post, r = M.step(pre, req=(0, "B"), resp_entry=0)
        self.assertEqual(r["req"][0], "stall")
        self.assertEqual(post[0]["st"], "FREE")
        _, r2 = M.step(post, req=(0, "B"))
        self.assertEqual(r2["req"], ("alloc", 0))

    def test_response_order_and_violations(self):
        pre = [ent(1, "RESPOND", w=("A", "B")), free(), free(), free()]
        p1, r1 = M.step(pre, resp_entry=0)
        self.assertEqual(r1["resp"], (0, "A"))
        self.assertEqual(p1[0]["st"], "RESPOND")
        _, r2 = M.step(M.new_state(), refill=1)
        self.assertIn("refill_unknown_or_duplicate", r2["violations"])
        _, r3 = M.step([ent(1, sent=False), free(), free(), free()], refill=0)
        self.assertIn("refill_unknown_or_duplicate", r3["violations"])

    def test_spec_condition_table(self):
        rows = [
            (False, None, True, True, "alloc"), (False, None, True, False, "stall"),
            (True, "WAIT_REFILL", True, True, "merge"), (True, "WAIT_REFILL", False, False, "stall"),
            (True, "RESPOND", True, True, "stall"),
        ]
        for same, st, room, fr, exp in rows:
            if same:
                pre = [ent(5, st, w=("A",) if room else ("A", "B")), free(), free(), free()]
                if not fr:
                    pre[1:] = [ent(11), ent(12), ent(13)]
            elif fr:
                pre = [free() for _ in range(4)]
            else:
                pre = [ent(i + 10) for i in range(4)]
            _, r = M.step(pre, req=(5, "N"))
            self.assertEqual(r["req"][0], exp)


class NocTest(unittest.TestCase):
    def test_nc01_reset(self):
        self.assertEqual(N.new_state(), {"credit": [4, 4], "owner": None})

    def test_nc02_zero_credit_return(self):
        pre = {"credit": [0, 4], "owner": None}
        _, v = N.step(pre, send=(0, 0, "single"), ret=0)
        self.assertIn((0, "send_without_credit"), v)
        post, v = N.step(pre, ret=0)
        self.assertEqual((post["credit"][0], v), (1, []))

    def test_nc03_vc_separate(self):
        post, v = N.step({"credit": [2, 1], "owner": None}, send=(0, 0, "single"), ret=1)
        self.assertEqual((post["credit"], v), ([1, 2], []))

    def test_nc04_nc08_simultaneous(self):
        self.assertEqual(N.credit_step(2, 0, 1, 1), (2, None))
        self.assertEqual(N.credit_step(4, 0, 1, 1), (4, None))

    def test_nc07_overflow_not_hidden(self):
        self.assertEqual(N.credit_step(4, 0, 0, 1), (4, "return_overflow"))

    def test_credit_table(self):
        for pre in range(5):
            for s in (0, 1):
                for r in (0, 1):
                    post, v = N.credit_step(pre, 0, s, r)
                    if (pre == 0 and s) or (pre == 4 and r and not s):
                        self.assertIsNotNone(v)
                    else:
                        self.assertEqual((post, v), (pre - s + r, None))

    def test_packet_lock(self):
        s = N.new_state()
        s, v = N.step(s, send=(0, 0, "head"))
        self.assertEqual((s["owner"], s["credit"]), ((0, 0), [3, 4]))
        _, v = N.step(s, send=(1, 1, "head"))
        self.assertIn((1, "interleave"), v)
        s, v = N.step(s, send=(0, 0, "body"))
        self.assertEqual(s["owner"], (0, 0))
        s, v = N.step(s, send=(0, 0, "tail"))
        self.assertEqual((s["owner"], v), (None, []))
        s, v = N.step(s, send=(0, 0, "single"))
        self.assertIsNone(s["owner"])

    def test_nc05_no_send_keeps_owner(self):
        s = {"credit": [2, 4], "owner": (0, 0)}
        post, v = N.step(s)
        self.assertEqual(post, s)


if __name__ == "__main__":
    unittest.main()
