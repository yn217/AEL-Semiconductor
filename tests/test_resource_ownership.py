"""EXT-115 candidate: exclusive single-edge vectors (OWN-E1..E8) and collision/parallel classification."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import resource_ownership as ro


def ev(res, owner="A", time=1, ref="r"):
    return dict(resourceKey=res, ownerKey=owner, time=time, evidenceRef=ref)


class Ownership(unittest.TestCase):
    def test_vectors(self):
        data = json.loads((ROOT / "tests/contracts/resource-ownership-vectors.json").read_text(encoding="utf-8"))
        for v in data["vectors"]:
            r = ro.exclusive_edge(v["pre"], v["release"], v["acquire"], v["policy"])
            got = "fail" if r["status"] == "violation" else r["owner"]
            self.assertEqual(got, v["expected"], v["id"])

    def test_unspecified_policy_is_unknown(self):
        r = ro.exclusive_edge("A", "A", "B", "unspecified")
        self.assertEqual(r["status"], "unknown")
        with self.assertRaises(ValueError):
            ro.exclusive_edge(None, None, "A", "bogus")

    def test_collision_vs_parallel(self):
        k = ["i0", "mshr", [0]]
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(k, "B"))["status"], "collision")
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(["i0", "mshr", [1]], "B"))["status"], "parallel")
        self.assertEqual(ro.classify_pair(ev(k, "A"), ev(k, "A"))["status"], "same_owner")
        self.assertEqual(ro.classify_pair(ev(k, "A", 1), ev(k, "B", 2))["status"], "parallel")

    def test_missing_evidence_holds(self):
        k = ["i0", "mshr", [0]]
        for field in ("ownerKey", "time", "evidenceRef", "resourceKey"):
            b = ev(k, "B")
            b[field] = None
            self.assertEqual(ro.classify_pair(ev(k, "A"), b)["status"], "hold", field)


K = ["i0", "mshr", [0]]


class Ledger(unittest.TestCase):
    def test_exclusive(self):
        L = ro.ResourceLedger(K, "exclusive")
        self.assertEqual(L.acquire("A")["status"], "ok")
        self.assertEqual(L.acquire("B")["reason"], "capacity exceeded")
        self.assertEqual(L.acquire("A")["reason"], "duplicate holder")
        r = L.release("B", 1, L.allocation_key)
        self.assertEqual(r["reason"], "release by non-holder")
        r = L.release("A", 1, L.allocation_key)
        self.assertTrue(r["resourceFreed"])
        self.assertEqual(L.release("A", 1, L.allocation_key)["status"], "violation")

    def test_generation_and_stale_release(self):
        L = ro.ResourceLedger(K, "exclusive")
        L.acquire("A")
        old = L.allocation_key
        L.release("A", 1, old)
        L.acquire("A")
        self.assertNotEqual(old, L.allocation_key)
        self.assertEqual(L.release("A", 1, old)["reason"], "stale or mismatched allocationKey")
        self.assertEqual(L.release("A", 1, L.allocation_key)["status"], "ok")

    def test_shared(self):
        L = ro.ResourceLedger(K, "shared", max_holders=2, allowed_owners={"A", "B", "C"})
        self.assertEqual(L.acquire("A")["status"], "ok")
        self.assertEqual(L.acquire("B")["status"], "ok")
        self.assertEqual(L.acquire("C")["reason"], "max holders exceeded")
        self.assertEqual(L.acquire("Z")["reason"], "owner not permitted")
        r = L.release("A", 1, L.allocation_key)
        self.assertFalse(r["resourceFreed"])
        self.assertTrue(L.release("B", 1, L.allocation_key)["resourceFreed"])

    def test_counted(self):
        L = ro.ResourceLedger(K, "counted", capacity=4)
        self.assertEqual(L.acquire("A", 3)["status"], "ok")
        self.assertEqual(L.acquire("B", 2)["reason"], "capacity exceeded")
        self.assertEqual(L.acquire("B", 0)["status"], "violation")
        self.assertEqual(L.release("A", 4, L.allocation_key)["reason"], "release units exceed held units")
        r = L.release("A", 1, L.allocation_key)
        self.assertFalse(r["holderReleased"])
        self.assertEqual(L.used_units, 2)
        self.assertEqual(L.check_invariants(), [])

    def test_batch_total_capacity_order_independent(self):
        reqs = [("A", 2, "e1"), ("B", 2, "e2"), ("C", 1, "e3")]
        for order in (reqs, reqs[::-1]):
            L = ro.ResourceLedger(K, "counted", capacity=4)
            self.assertEqual(L.acquire_batch(order)["reason"], "capacity exceeded")
            self.assertEqual(L.used_units, 0)
        L = ro.ResourceLedger(K, "counted", capacity=5)
        self.assertEqual(L.acquire_batch(reqs)["status"], "ok")
        dup = ro.ResourceLedger(K, "counted", capacity=5).acquire_batch([("A", 1, "x"), ("A", 1, "y")])
        self.assertEqual(dup["reason"], "duplicate holder")

    def test_reservation_consuming(self):
        L = ro.ResourceLedger(K, "counted", capacity=2, reservation_consumes=True)
        self.assertEqual(L.reserve("r1", "A", 2)["status"], "ok")
        self.assertEqual(L.acquire("B", 1)["reason"], "capacity exceeded")
        self.assertEqual(L.reserve("r1", "B", 1)["reason"], "duplicate reservation")
        self.assertEqual(L.commit("r1")["status"], "ok")
        self.assertEqual(L.used_units, 2)
        self.assertEqual(L.check_invariants(), [])
        self.assertEqual(L.commit("r1")["reason"], "unknown reservation")

    def test_reservation_cancel_and_non_consuming(self):
        L = ro.ResourceLedger(K, "counted", capacity=2, reservation_consumes=True)
        L.reserve("r1", "A", 2)
        self.assertEqual(L.cancel("r1")["status"], "ok")
        self.assertEqual(L.acquire("B", 2)["status"], "ok")
        self.assertEqual(L.cancel("r1")["status"], "violation")
        N = ro.ResourceLedger(K, "counted", capacity=1, reservation_consumes=False)
        N.reserve("r1", "A")
        N.reserve("r2", "B")
        self.assertEqual(N.commit("r1")["status"], "ok")
        self.assertEqual(N.commit("r2")["reason"], "capacity exceeded")
        self.assertIn("r2", N.snapshot()["pendingReservationRefs"])

    def test_reservation_policy_unspecified_is_unknown(self):
        L = ro.ResourceLedger(K, "counted", capacity=2)
        self.assertEqual(L.reserve("r1", "A")["status"], "unknown")

    def test_transfer(self):
        L = ro.ResourceLedger(K, "exclusive")
        L.acquire("A")
        self.assertEqual(L.transfer("A", "B", L.allocation_key)["reason"], "transfer not permitted by contract")
        T = ro.ResourceLedger(K, "exclusive", transfer_allowed=True)
        T.acquire("A")
        key = T.allocation_key
        self.assertEqual(T.transfer("B", "C", key)["reason"], "transfer from non-holder")
        self.assertEqual(T.transfer("A", "A", key)["reason"], "duplicate holder")
        self.assertEqual(T.transfer("A", "B", key)["status"], "ok")
        self.assertEqual(list(T.holders), ["B"])
        self.assertEqual(T.generation, 1)
        self.assertEqual(T.transfer("B", "C", [K, 9, 9])["status"], "violation")

    def test_reset(self):
        L = ro.ResourceLedger(K, "counted", capacity=2, reservation_consumes=True)
        L.acquire("A")
        L.reserve("r", "B")
        old = L.allocation_key
        L.reset()
        self.assertEqual((L.used_units, L.reserved_units), (0, 0))
        self.assertNotEqual(old, L.allocation_key)
        self.assertEqual(L.release("A", 1, old)["status"], "violation")
        self.assertEqual(L.acquire("A")["status"], "ok")

    def test_bad_construction(self):
        for kw in (dict(mode="x"), dict(mode="counted"), dict(mode="shared"), dict(mode="exclusive", capacity=2)):
            with self.assertRaises(ValueError):
                ro.ResourceLedger(K, **kw)
        self.assertEqual(ro.ResourceLedger(K, "exclusive").acquire(None)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
