"""#359: docs/48 acceptance (48-AT-01..05, PERF-D01..D05) on isolated in-memory fixtures.

Expected values come from docs/48 section 9.2 and the contract case text, computed here with Decimal,
not by calling the product. Items the product cannot yet do are marked expectedFailure only where the test
fails today (48-AT-04 reverse movement); nothing else is skipped or xfailed.
Passing here is not acceptance: independent review is still required (docs/11 section 5, docs/35).
"""
import copy
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import performance_contract as pc
import performance_view as pv

CONTRACT = ROOT / "tests" / "contracts" / "hardware-domain-detail-part2.json"

# Oracle (docs/48 9.2): theoretical peak = width x frequency x transfers/edge; byte/s = bit/8; GB = 10^9 byte.
PEAK_GBPS = Decimal(256) * Decimal(10) ** 9 * 1 / 8 / Decimal(10) ** 9

BASE = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="t", profileId="P1",
            baseSnapshotId="S1", instancePath=["top"], sourceAnchorRefs=["A1"])


def K(v):
    return {"state": "known", "value": v}


METRIC = dict(BASE, id="M1", title="bw", kind="Metric", metricKind="bandwidth", unit="GB/s",
              eventStart="accept", eventEnd="accept", aggregation="mean", limit=K("16"),
              comparison="ge", scope="port")
MEAS = dict(BASE, id="X1", title="x", kind="Measurement", metricRef="M1", sampleCount="1000",
            value=K("16"), distribution=None, provenance="executionEvidence")


def check(*recs, profile="P1", snap="S1"):
    return pc.check_records([copy.deepcopy(r) for r in recs], profile, snap)


def budget(agg="mean", limit="16"):
    return dict(id="B1", metricRef="M1", limit=limit, comparison=">=", aggregation=agg, unit="GB/s")


def measured(value, agg="mean", **kw):
    return dict(id="X1", metricRef="M1", value=value, aggregation=agg, unit="GB/s", sampleCount=1000,
                snapshot="S1", profile="P1", **kw)


def rows(budgets, measurements, snap="S1", profile="P1"):
    return pv.budget_vs_measured(budgets, measurements, snap, profile)


def need(name):
    fn = getattr(pc, name, None)
    if fn is None:
        raise AssertionError("NOT IMPLEMENTED: performance_contract.%s (docs/48 9.2)" % name)
    return fn


class ContractIds(unittest.TestCase):
    def test_oracle_peak_is_32(self):
        self.assertEqual(PEAK_GBPS, 32)

    def test_contract_lists_every_perf_id_unrun(self):
        cases = {c["id"]: c for c in json.loads(CONTRACT.read_text(encoding="utf-8"))["cases"]}
        for n in range(1, 6):
            self.assertEqual(cases["PERF-D0%d" % n]["status"], "not_run")


class At01(unittest.TestCase):
    def test_boundary_equal_passes_and_just_below_fails(self):
        self.assertEqual(rows([budget()], [measured("16")])[0]["status"], "pass")
        self.assertEqual(rows([budget()], [measured("15.99")])[0]["status"], "fail")
        self.assertEqual(rows([budget()], [measured("32")])[0]["margin"], "-16")

    def test_zero_is_a_measured_value_not_unknown(self):
        self.assertEqual(rows([budget()], [measured("0")])[0]["status"], "fail")


class At02(unittest.TestCase):
    def test_shortfall_is_detected_with_evidence(self):
        r = rows([budget()], [measured("8")])[0]
        self.assertEqual((r["status"], r["value"], r["limit"], r["measurementId"]), ("fail", "8", "16", "X1"))

    def test_competing_stall_causality_needs_evidence(self):
        injected = {g["resource"]: g for g in pv.stall_candidates(
            [dict(resource="arb"), dict(resource="fifo", evidenceRefs=["E1"])])}
        self.assertEqual((injected["arb"]["causality"], injected["arb"]["evidenceRefs"]), ("unknown", []))
        self.assertEqual((injected["fifo"]["causality"], injected["fifo"]["evidenceRefs"]), ("evidenced", ["E1"]))
        alone = {g["resource"]: g for g in pv.stall_candidates([dict(resource="fifo", evidenceRefs=["E1"])])}
        self.assertEqual(sorted(alone), ["fifo"])
        self.assertEqual((alone["fifo"]["causality"], alone["fifo"]["evidenceRefs"]), ("evidenced", ["E1"]))


class At03(unittest.TestCase):
    def test_value_states_stay_distinct(self):
        reasons = {s: check(dict(MEAS, value={"state": s}), METRIC)["X1"]["errors"]
                   for s in ("unknown", "undefined", "notApplicable", "unjudged")}
        self.assertEqual(len({tuple(v) for v in reasons.values()}), 4)
        self.assertEqual(check(MEAS, METRIC)["X1"]["status"], "valid")

    def test_missing_budget_and_missing_measurement_are_unknown_with_reasons(self):
        self.assertEqual(rows([budget(limit=None)], [measured("16")])[0]["reason"], "budget_undefined")
        self.assertEqual(rows([budget()], [])[0]["reason"], "measurement_missing")
        self.assertEqual(rows([budget()], [dict(measured("x"), value=None)])[0]["reason"], "measurement_undefined")


class At04(unittest.TestCase):
    def test_records_without_source_anchor_are_rejected(self):
        self.assertEqual(check(METRIC)["M1"]["status"], "valid")
        self.assertEqual(check(dict(METRIC, sourceAnchorRefs=[]))["M1"]["status"], "invalid")

    def test_gui_view_has_browser_operation_coverage(self):
        script = (ROOT / 'tests/workbench_performance_contract_browser.cjs').read_text(encoding='utf8')
        for selector in ('data-pf-budget', 'data-pf-txn', 'data-pf-stall', 'data-pf-selected'):
            self.assertIn(selector, script)

    @unittest.expectedFailure
    def test_reverse_movement_from_source_to_performance_item_is_implemented(self):
        module = (ROOT / 'viewer/features/contracts/performance-contract.mjs').read_text(encoding='utf8')
        self.assertRegex(module, r"export function performanceItemsForAnchor\(")


class At05(unittest.TestCase):
    def test_profile_or_snapshot_change_makes_old_evidence_stale_not_passing(self):
        self.assertEqual(check(METRIC, MEAS)["X1"]["status"], "valid")
        for kw in (dict(profile="P2"), dict(snap="S2")):
            self.assertEqual(check(METRIC, MEAS, **kw)["X1"]["status"], "stale")
        self.assertEqual(rows([budget()], [measured("16")], snap="S2")[0]["reason"], "stale_snapshot_or_profile")
        self.assertEqual(rows([budget()], [measured("16")], profile="P2")[0]["status"], "unknown")


class PerfD01(unittest.TestCase):
    def test_theoretical_peak_32(self):
        fn = need("theoretical_bandwidth_gbps")
        self.assertEqual(Decimal(str(fn(width_bits=256, freq_hz=10**9, transfers_per_edge=1))), PEAK_GBPS)

    def test_fault_wrong_width_gives_different_value(self):
        fn = need("theoretical_bandwidth_gbps")
        self.assertNotEqual(Decimal(str(fn(width_bits=128, freq_hz=10**9, transfers_per_edge=1))), PEAK_GBPS)


class PerfD02(unittest.TestCase):
    def test_half_accept_gives_16_distinct_from_theory(self):
        fn = need("measured_bandwidth_gbps")
        got = Decimal(str(fn(accepted_payload_bits=256 * 500, window_ns=1000)))
        self.assertEqual(got, Decimal(16))
        self.assertNotEqual(got, PEAK_GBPS)

    def test_invalid_inputs_are_unknown(self):
        fn = need("measured_bandwidth_gbps")
        for bits, ns in ((None, 1000), (-1, 1000), (1, 0), (1, -5)):
            self.assertEqual(fn(accepted_payload_bits=bits, window_ns=ns)["state"], "unknown")
        self.assertEqual(need("theoretical_bandwidth_gbps")(0, 10**9, 1)["state"], "unknown")


class PerfD03(unittest.TestCase):
    def test_max_budget_is_not_satisfied_by_mean_measurement(self):
        r = rows([budget("max")], [measured("16", "mean")])[0]
        self.assertEqual((r["status"], r["reason"]), ("unknown", "aggregation_mismatch"))
        self.assertEqual(rows([budget("max")], [measured("16", "max")])[0]["status"], "pass")


class PerfD04(unittest.TestCase):
    def test_known_window_gives_known_bandwidth(self):
        fn = need("measured_bandwidth_gbps")
        self.assertEqual(Decimal(str(fn(accepted_payload_bits=256 * 500, window_ns=1000))), Decimal(16))

    def test_unknown_window_gives_unknown_bandwidth(self):
        fn = need("measured_bandwidth_gbps")
        r = fn(accepted_payload_bits=256 * 500, window_ns=None)
        self.assertEqual(r.get("state") if isinstance(r, dict) else r, "unknown")


class PerfD05(unittest.TestCase):
    def test_cross_domain_cycle_addition_rejected_same_domain_allowed(self):
        add = need("add_cycles")
        clocks = {"clkA": 10**9, "clkB": 5 * 10**8}
        ok = add([(3, "clkA"), (4, "clkA")], clocks)
        self.assertEqual(Decimal(ok["seconds"]), Decimal(7) / 10**9)
        bad = add([(3, "clkA"), (4, "clkB")], clocks)
        self.assertEqual((bad["status"], bad["reasons"]), ("unknown", ["cross-domain-cycle-sum"]))
        self.assertNotIn("seconds", bad)


if __name__ == "__main__":
    unittest.main()
