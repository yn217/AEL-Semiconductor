"""EXT-115 candidate: exclusive single-edge vectors (OWN-E1..E8) and collision/parallel classification."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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


class OwnershipHistory(unittest.TestCase):
    def test_ordered_history_and_missing_evidence(self):
        contract = dict(id="OWN", revision=1, profileId="p", resourceRef="mshr",
                        coordinateAxes=["index"], capacity=1, mode="exclusive", acquireRule="acquire",
                        releaseRule="release", reusePolicy="pre_free_only", resetPolicy="reset",
                        sourceAnchorRefs=["anchor"])
        basis = dict(kind="reset_prefix", ref="reset")
        edges = [
            dict(time=1, domain="clk", operations=[dict(kind="acquire", owner="A", eventRef="a", evidenceRef="s")]),
            dict(time=2, domain="clk", operations=[dict(kind="release", owner="A", allocationKey=[K, 0, 1],
                                                      eventRef="b", evidenceRef="s")])]
        result = ro.ownership_history(contract, "i0", dict(index=0), basis, edges)
        self.assertEqual(result["status"], "pass_limited")
        self.assertEqual(result["rows"][0]["ledger"]["usedUnits"], 1)
        self.assertEqual(result["rows"][1]["ledger"]["usedUnits"], 0)
        del edges[0]["operations"][0]["evidenceRef"]
        result = ro.ownership_history(contract, "i0", dict(index=0), basis, edges)
        self.assertEqual((result["status"], len(result["rows"])), ("unknown", 1))
        result = ro.ownership_history(contract, "i0", {}, basis, edges)
        self.assertIsNone(result["resourceKey"])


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


BASIS = dict(kind="reset_prefix", ref="rst-0")


def ready(mode="exclusive", **kw):
    kw.setdefault("capacity", 1 if mode == "exclusive" else 4)
    return ro.ResourceLedger(K, mode, initial_basis=BASIS, **kw)


def op(kind, owner=None, key=None, **extra):
    d = dict(kind=kind, owner=owner, allocationKey=key, eventRef=f"{kind}-{owner}")
    d.update(extra)
    return d


class Contract(unittest.TestCase):
    def contract(self, **kw):
        c = dict(id="c1", revision=1, profileId="p", resourceRef="mshr_entry", coordinateAxes=["bank", "entry"],
                 capacity=4, mode="counted", acquireRule="a", releaseRule="r", reusePolicy="pre_free_only",
                 resetPolicy="reset_prefix", sourceAnchorRefs=["spec#1"])
        c.update(kw)
        return c

    def test_resource_key_is_canonical_and_references_resource(self):
        c = self.contract()
        self.assertEqual(ro.validate_contract(c), [])
        self.assertEqual(ro.resource_key(c, "i0", {"entry": 2, "bank": 1}), ["i0", "mshr_entry", [1, 2]])

    def test_unobserved_correlation_is_unknown(self):
        c = self.contract()
        self.assertIsNone(ro.resource_key(c, None, {"bank": 0, "entry": 0}))
        self.assertIsNone(ro.resource_key(c, "i0", {"bank": 0}))
        self.assertIsNone(ro.resource_key(c, "i0", {"bank": True, "entry": 0}))

    def test_malformed_contract_is_reported(self):
        self.assertIn("missing id", ro.validate_contract(self.contract(id="")))
        self.assertIn("unknown mode", ro.validate_contract(self.contract(mode="x")))
        self.assertIn("unknown reusePolicy", ro.validate_contract(self.contract(reusePolicy="x")))
        self.assertIn("coordinateAxes must be unique", ro.validate_contract(self.contract(coordinateAxes=["a", "a"])))
        with self.assertRaises(ValueError):
            ro.resource_key(self.contract(capacity=0), "i0", {"bank": 0, "entry": 0})


class InitialState(unittest.TestCase):
    def test_without_basis_edges_are_unknown(self):
        L = ro.ResourceLedger(K, "exclusive")
        self.assertEqual(L.snapshot()["quality"], "unknown")
        r = L.apply_edge([op("acquire", "A", L.allocation_key)], "pre_free_only")
        self.assertEqual(r["status"], "unknown")

    def test_reset_prefix_and_approved_checkpoint_initialize(self):
        L = ro.ResourceLedger(K, "exclusive")
        self.assertEqual(L.initialize(dict(kind="reset_prefix", ref="rst-0"))["status"], "ok")
        self.assertEqual(L.snapshot()["quality"], "initialized")
        self.assertEqual(L.snapshot()["initialBasis"], dict(kind="reset_prefix", ref="rst-0"))
        C = ro.ResourceLedger(K, "exclusive")
        self.assertEqual(C.initialize(dict(kind="checkpoint", ref="cp", approved=True))["status"], "ok")

    def test_unapproved_or_missing_basis_is_unknown(self):
        L = ro.ResourceLedger(K, "exclusive")
        self.assertEqual(L.initialize(dict(kind="checkpoint", ref="cp"))["reason"], "checkpoint not approved")
        self.assertEqual(L.initialize(dict(kind="checkpoint", ref="cp", approved=False))["status"], "unknown")
        self.assertEqual(L.initialize(dict(kind="reset_prefix"))["status"], "unknown")
        self.assertEqual(L.initialize("rst")["status"], "unknown")
        self.assertEqual(L.snapshot()["quality"], "unknown")

    def test_initialize_on_busy_ledger_is_violation(self):
        L = ro.ResourceLedger(K, "exclusive")
        L.acquire("A")
        self.assertEqual(L.initialize(BASIS)["status"], "violation")

    def test_constructor_rejects_unapproved_checkpoint(self):
        with self.assertRaises(ValueError):
            ro.ResourceLedger(K, "exclusive", initial_basis=dict(kind="checkpoint", ref="cp"))

    def test_reset_with_ref_sets_quality(self):
        L = ro.ResourceLedger(K, "exclusive")
        L.reset(ref="rst-2")
        self.assertEqual(L.snapshot()["quality"], "initialized")


class SameEdge(unittest.TestCase):
    def test_release_then_acquire_only_when_policy_allows(self):
        L = ready()
        L.acquire("A")
        ops = [op("release", "A", L.allocation_key), op("acquire", "B")]
        self.assertEqual(ro.ResourceLedger.apply_edge(L, ops, "pre_free_only")["reason"],
                         "same-edge reuse not allowed")
        self.assertEqual(ro.ResourceLedger.apply_edge(L, ops, "explicit_other")["status"], "unknown")
        self.assertEqual(ro.ResourceLedger.apply_edge(L, ops, "unspecified")["status"], "unknown")
        self.assertEqual(L.holders.keys(), {"A"})
        r = L.apply_edge(ops, "release_then_acquire")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(list(L.holders), ["B"])

    def test_order_independent(self):
        for order in (0, 1):
            L = ready()
            L.acquire("A")
            ops = [op("release", "A", L.allocation_key), op("acquire", "B")]
            L.apply_edge(ops if order == 0 else ops[::-1], "release_then_acquire")
            self.assertEqual(list(L.holders), ["B"])

    def test_generation_changes_when_edge_reoccupies(self):
        L = ready()
        L.acquire("A")
        old = L.allocation_key
        L.apply_edge([op("release", "A", old), op("acquire", "B")], "release_then_acquire")
        self.assertNotEqual(old, L.allocation_key)
        self.assertEqual(L.apply_edge([op("release", "B", old)], "pre_free_only")["reason"],
                         "stale or mismatched allocationKey")

    def test_double_release_is_violation(self):
        L = ready("counted", capacity=4)
        L.acquire("A", 2)
        key = L.allocation_key
        r = L.apply_edge([op("release", "A", key, units=1), op("release", "A", key, units=1)], "pre_free_only")
        self.assertEqual(r["reason"], "double release")
        self.assertEqual(L.used_units, 2)

    def test_failed_edge_is_atomic(self):
        L = ready("counted", capacity=3)
        L.acquire("A", 2)
        key = L.allocation_key
        before = L.snapshot()
        r = L.apply_edge([op("release", "A", key, units=1), op("acquire", "B", units=3)], "release_then_acquire")
        self.assertEqual(r["reason"], "capacity exceeded")
        self.assertEqual(L.snapshot(), before)

    def test_duplicate_and_non_holder(self):
        L = ready("shared", max_holders=2, allowed_owners={"A", "B"})
        L.acquire("A")
        key = L.allocation_key
        self.assertEqual(L.apply_edge([op("acquire", "A")], "pre_free_only")["reason"], "duplicate holder")
        self.assertEqual(L.apply_edge([op("release", "B", key)], "pre_free_only")["reason"],
                         "release by non-holder")
        self.assertEqual(L.apply_edge([op("acquire", "Z")], "pre_free_only")["reason"], "owner not permitted")

    def test_violation_reports_offending_source(self):
        L = ready()
        r = L.apply_edge([op("release", "B", L.allocation_key, source="environment")], "pre_free_only")
        self.assertEqual((r["reason"], r["violationSource"]), ("release by non-holder", "environment"))
        r = L.apply_edge([op("acquire", "B", units=0)], "pre_free_only")
        self.assertEqual(r["violationSource"], "unknown")

    def test_unit_mismatch(self):
        L = ready()
        self.assertEqual(L.apply_edge([op("acquire", "A", unit="byte")], "pre_free_only")["reason"], "unit mismatch")

    def test_reset_alone_and_with_others(self):
        L = ready()
        L.acquire("A")
        self.assertEqual(L.apply_edge([op("reset", ref="rst-1")], "pre_free_only")["status"], "ok")
        self.assertEqual(L.holders, {})
        L.acquire("A")
        r = L.apply_edge([op("reset", ref="rst-1"), op("release", "A", L.allocation_key)], "pre_free_only")
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(list(L.holders), ["A"])

    def test_cross_domain_order_is_unknown(self):
        L = ready()
        L.acquire("A")
        r = L.apply_edge([op("release", "A", L.allocation_key, domain="clk_a"),
                          op("acquire", "B", domain="clk_b")], "release_then_acquire")
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(list(L.holders), ["A"])


class Finding(unittest.TestCase):
    def test_all_fields_present(self):
        f = ro.make_finding("EXT-115", "d", ["i0", "r", [0]], [["i0", "r", [0]], 0, 1], ["e1"], "OBL-1",
                            "pending", "deadline not defined", "released", "held", ["spec#1"])
        self.assertEqual(set(f), {"contractRef", "scopeDigest", "resourceKey", "allocationKey", "eventRefs",
                                  "obligationRef", "status", "reason", "expected", "observed", "sourceRefs",
                                  "violationSource"})
        self.assertEqual(f["status"], "pending")

    def test_unknown_status_rejected(self):
        with self.assertRaises(ValueError):
            ro.make_finding("c", "d", None, None, [], "o", "pass", "", "", "", [])


if __name__ == "__main__":
    unittest.main()

class MalformedResourceKeyTest(unittest.TestCase):
    def test_invalid_keys_do_not_report_parallel_or_collision(self):
        valid = ev(["i0", "mshr", [0]])
        for key in ("abc", [], ["i0", "mshr", None]):
            self.assertEqual(ro.classify_pair(valid, ev(key, "B"))["status"], "hold")
        self.assertEqual(ro.classify_pair(valid, ev(("i0", "mshr", (0,)), "B"))["status"], "collision")
