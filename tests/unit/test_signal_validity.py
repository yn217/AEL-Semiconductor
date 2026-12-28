import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import signal_validity as sv

SRC = ["examples/sync_fifo/rtl/sync_fifo.sv#L40-42"]
BASE = {"id": "SV-FIFO-008", "revision": 1, "profileId": "p1", "observableRef": "rd_data", "domainRef": "clk",
        "phase": "post", "bitRanges": [[7, 0]], "validPredicate": {"signal": "rd_valid", "equals": "1"},
        "sourceAnchorRefs": SRC,
        "obligations": [
            {"id": "value", "kind": "value", "guard": None, "expectation": {"kind": "literal", "value": "10100101"},
             "sourceAnchorRefs": SRC},
            {"id": "hold", "kind": "hold", "guard": {"signal": "rd_en", "equals": "0"},
             "expectation": {"kind": "hold"}, "sourceAnchorRefs": SRC},
            {"id": "dc", "kind": "value", "guard": None, "expectation": {"kind": "dont_care"},
             "sourceAnchorRefs": SRC}]}


def run(oid, sig, prior=None, contract=BASE):
    c = sv.parse_contract(contract, 8)
    o = next(x for x in c.obligations if x.id == oid)
    return sv.evaluate(c, o, {"eventRef": "e1", "signals": sig}, "d1", prior)


class SignalValidity(unittest.TestCase):
    def test_read_endpoint_candidate_and_profile(self):
        from types import SimpleNamespace
        from sael.server.api_read import View
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="p1", anchor_spans={}, diagnostics=[])
        view.snapshot = "snap"
        view.key = b"test"
        view.records = {}
        view.denied = set()
        import json
        payload = dict(width=8, contract=BASE, samples=[
            {"eventRef": "e", "signals": {"rd_valid": "0", "rd_data": "10100101"}}])
        query = dict(profile="p1", snapshot="snap", records=json.dumps(payload))
        status, result = view.get("/api/v1/signal-validity", query)
        self.assertEqual(status, 200)
        self.assertEqual(result["data"]["rows"][0]["status"], "not_applicable")
        self.assertEqual(result["data"]["rows"][0]["observation"], "known")
        payload["contract"] = dict(BASE, profileId="other")
        self.assertEqual(view.get("/api/v1/signal-validity", dict(query, records=json.dumps(payload)))[0], 409)

    def test_valid_match_and_mismatch(self):
        r = run("value", {"rd_valid": "1", "rd_data": "10100101", "rd_en": "1"})
        self.assertEqual((r["validity"], r["observation"], r["status"]), ("valid", "known", "pass"))
        self.assertEqual(r["sourceRefs"], SRC)
        self.assertEqual(run("value", {"rd_valid": "1", "rd_data": "10100100"})["status"], "fail")

    def test_invalid_not_applicable_but_data_kept(self):
        r = run("value", {"rd_valid": "0", "rd_data": "11111111"})
        self.assertEqual((r["validity"], r["status"], r["observation"]), ("invalid", "not_applicable", "known"))

    def test_hold_still_evaluated_while_invalid(self):
        s = {"rd_valid": "0", "rd_en": "0", "rd_data": "00001111"}
        self.assertEqual(run("hold", s, {"rd_data": "00001111"})["status"], "pass")
        self.assertEqual(run("hold", s, {"rd_data": "00001110"})["status"], "fail")
        self.assertEqual(run("hold", s)["status"], "unknown")

    def test_missing_is_unknown_not_zero(self):
        r = run("value", {"rd_valid": "1"})
        self.assertEqual((r["observation"], r["status"]), ("missing", "unknown"))
        r = run("value", {"rd_data": "10100101"})
        self.assertEqual((r["validity"], r["status"]), ("unknown", "unknown"))
        self.assertEqual(run("value", {"rd_valid": "1", "rd_data": "1"})["status"], "unknown")
        self.assertEqual(run("value", {"rd_valid": "10", "rd_data": "10100101"})["validity"], "unknown")
        self.assertEqual(run("hold", {"rd_valid": "0", "rd_en": "0", "rd_data": "00001111"},
                             {"rd_data": "1"})["status"], "unknown")

    def test_xz(self):
        r = run("value", {"rd_valid": "1", "rd_data": "1010x1z1"})
        self.assertEqual((r["observation"], r["status"]), ("mixed_xz", "fail"))
        self.assertEqual(run("value", {"rd_valid": "x", "rd_data": "10100101"})["validity"], "unknown")
        s = {"rd_valid": "0", "rd_en": "0", "rd_data": "0000000x"}
        self.assertEqual(run("hold", s, {"rd_data": "0000000x"})["status"], "unknown")

    def test_dont_care_is_not_pass(self):
        self.assertEqual(run("dc", {"rd_valid": "1", "rd_data": "00000000"})["status"], "not_applicable")

    def test_mask_bits(self):
        c = copy.deepcopy(BASE)
        c["bitRanges"] = [[7, 4]]
        c["obligations"][0]["expectation"]["value"] = "1010"
        r = run("value", {"rd_valid": "1", "rd_data": "1010xxxx"}, contract=c)
        self.assertEqual((r["status"], r["observation"], r["comparedBitRanges"]), ("pass", "known", [[7, 4]]))

    def test_static_errors(self):
        def bad(**kw):
            c = copy.deepcopy(BASE)
            c.update(kw)
            with self.assertRaises(sv.ContractError):
                sv.parse_contract(c, 8)
        bad(bitRanges=[[8, 0]])
        bad(bitRanges=[[3, 0], [2, 1]])
        bad(validPredicate={"signal": "v", "equals": "x"})
        bad(obligations=[])
        bad(sourceAnchorRefs=[])
        bad(extra=1)

    def test_locate_valid_predicate_on_real_rtl(self):
        root = Path(__file__).resolve().parents[2]
        c = copy.deepcopy(BASE)
        c["sourceAnchorRefs"] = ["examples/sync_fifo/rtl/sync_fifo.sv#L44-48"]
        r = sv.locate_valid_predicate(sv.parse_contract(c, 8), root)
        self.assertEqual(r["status"], "located")
        self.assertEqual([x["line"] for x in r["lines"]], [45, 48])
        self.assertIn("rd_valid", r["lines"][1]["text"])

    def test_locate_unresolved_not_guessed(self):
        root = Path(__file__).resolve().parents[2]
        # BASE anchors L40-42 do not mention rd_valid: stay unresolved even though it appears at L45/48
        r = sv.locate_valid_predicate(sv.parse_contract(BASE, 8), root)
        self.assertEqual((r["status"], r["lines"]), ("unresolved", []))
        for ref in ("nope.sv#L1", "examples/sync_fifo/rtl/sync_fifo.sv#L9999", "../x.sv#L1", "bad-anchor"):
            c = copy.deepcopy(BASE)
            c["sourceAnchorRefs"] = [ref]
            r = sv.locate_valid_predicate(sv.parse_contract(c, 8), root)
            self.assertEqual(r["status"], "unresolved", ref)
            self.assertEqual(len(r["diagnostics"]), 1, ref)

    def test_knownness_requires_known_bits(self):
        c = copy.deepcopy(BASE)
        c["obligations"] = [{"id": "known", "kind": "knownness", "guard": None,
                             "expectation": {"kind": "literal"}, "sourceAnchorRefs": SRC}]
        self.assertEqual(run("known", {"rd_valid": "1", "rd_data": "10100101"}, contract=c)["status"], "pass")
        self.assertEqual(run("known", {"rd_valid": "1", "rd_data": "1010x101"}, contract=c)["status"], "fail")

    def test_forbidden_output_and_stimulus_are_distinct(self):
        c = copy.deepcopy(BASE)
        c["obligations"] = [
            {"id": "fo", "kind": "forbidden_value", "guard": None,
             "expectation": {"kind": "literal", "value": "11111111", "role": "output"}, "sourceAnchorRefs": SRC},
            {"id": "fs", "kind": "forbidden_value", "guard": None,
             "expectation": {"kind": "literal", "value": "11111111", "role": "stimulus", "signal": "wr_data"},
             "sourceAnchorRefs": SRC}]
        r = run("fo", {"rd_valid": "1", "rd_data": "11111111"}, contract=c)
        self.assertEqual((r["status"], r["reason"]), ("fail", "forbidden output observed"))
        self.assertEqual(run("fo", {"rd_valid": "1", "rd_data": "1111111x"}, contract=c)["status"], "unknown")
        r = run("fs", {"rd_valid": "1", "rd_data": "00000000", "wr_data": "11111111"}, contract=c)
        self.assertEqual((r["status"], r["reason"]), ("fail", "forbidden stimulus observed"))
        self.assertEqual(run("fs", {"rd_valid": "1", "rd_data": "11111111", "wr_data": "00000000"},
                             contract=c)["status"], "pass")

    def test_mask_derived_from_expectation(self):
        c = copy.deepcopy(BASE)
        c["obligations"][0]["expectation"] = {"kind": "literal", "value": "1010", "bitRanges": [[7, 4]]}
        r = run("value", {"rd_valid": "1", "rd_data": "1010xxxx"}, contract=c)
        self.assertEqual((r["status"], r["comparedBitRanges"]), ("pass", [[7, 4]]))
        c["obligations"][0]["expectation"] = {"kind": "literal", "value": "", "bitRanges": []}
        self.assertEqual(run("value", {"rd_valid": "1", "rd_data": "10100101"}, contract=c)["status"],
                         "not_applicable")

    def test_mask_outside_contract_range_is_static_error(self):
        c = copy.deepcopy(BASE)
        c["bitRanges"] = [[3, 0]]
        c["obligations"][0]["expectation"] = {"kind": "unknown", "bitRanges": [[7, 4]]}
        with self.assertRaises(sv.ContractError):
            sv.parse_contract(c, 8)

    def test_static_reference_and_width_diagnostics(self):
        c = sv.parse_contract(BASE, 8)
        base = {"rd_valid": "1", "rd_data": "10100101"}
        ok = sv.observed_widths([{"eventRef": "e", "signals": dict(base, rd_en="0")}])
        self.assertEqual(sv.check_static(c, signal_widths=ok), [])
        wide = sv.observed_widths([{"eventRef": "e", "signals": dict(base, rd_en="11")}])
        self.assertEqual(sv.check_static(c, signal_widths=wide),
                         [{"stage": "width", "reason": "rd_en width 2 differs from 1", "obligationId": "hold"}])
        missing = sv.observed_widths([{"eventRef": "e", "signals": {"rd_valid": "1"}}])
        self.assertEqual({d["obligationId"] for d in sv.check_static(c, signal_widths=missing)}, {None, "hold"})

    def test_stability_holds_while_stalled(self):
        c = copy.deepcopy(BASE)
        c["obligations"] = [{"id": "stall", "kind": "stability", "guard": {"signal": "rd_ready", "equals": "0"},
                             "expectation": {"kind": "hold"}, "sourceAnchorRefs": SRC}]
        s = {"rd_valid": "1", "rd_ready": "0", "rd_data": "00001111"}
        self.assertEqual(run("stall", s, {"rd_data": "00001111"}, contract=c)["status"], "pass")
        self.assertEqual(run("stall", s, {"rd_data": "00001110"}, contract=c)["status"], "fail")
        self.assertEqual(run("stall", dict(s, rd_valid="0"), {"rd_data": "00001110"}, contract=c)["status"],
                         "not_applicable")

    def test_consumption_needs_explicit_guard(self):
        c = copy.deepcopy(BASE)
        c["obligations"] = [{"id": "cons", "kind": "consumption", "guard": None,
                             "expectation": {"kind": "literal", "value": "10100101"}, "sourceAnchorRefs": SRC}]
        self.assertEqual(run("cons", {"rd_valid": "0", "rd_data": "10100101"}, contract=c)["status"], "unknown")
        c["obligations"][0]["guard"] = {"signal": "rd_en", "equals": "1"}
        self.assertEqual(run("cons", {"rd_valid": "0", "rd_en": "1", "rd_data": "10100101"},
                             contract=c)["status"], "pass")

    def test_case_equality_only_when_declared(self):
        c = copy.deepcopy(BASE)
        c["obligations"][1]["expectation"] = {"kind": "hold", "compare": "case_equality"}
        s = {"rd_valid": "0", "rd_en": "0", "rd_data": "0000000x"}
        self.assertEqual(run("hold", s, {"rd_data": "0000000x"}, contract=c)["status"], "pass")
        self.assertEqual(run("hold", dict(s, rd_data="0000000z"), {"rd_data": "0000000x"}, contract=c)["status"],
                         "fail")

    def test_aggregate_fail_first_and_not_applicable_is_not_pass(self):
        self.assertEqual(sv.aggregate([{"status": "fail"}, {"status": "unknown"}]), "fail")
        self.assertEqual(sv.aggregate([{"status": "unknown"}, {"status": "pass"}]), "incomplete")
        self.assertEqual(sv.aggregate([{"status": "not_applicable"}]), "not_applicable")
        self.assertEqual(sv.aggregate([{"status": "pass"}, {"status": "not_applicable"}]), "pass")
        self.assertEqual(sv.aggregate([]), "not_run")

    def test_endpoint_hold_uses_previous_sample(self):
        from types import SimpleNamespace
        from sael.server.api_read import View
        import json
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="p1", anchor_spans={}, diagnostics=[])
        view.snapshot = "snap"
        view.key = b"test"
        view.records = {}
        view.denied = set()
        samples = [{"eventRef": "e1", "signals": {"rd_valid": "0", "rd_en": "0", "rd_data": "00001111"}},
                   {"eventRef": "e2", "signals": {"rd_valid": "0", "rd_en": "0", "rd_data": "00001110"}}]
        query = dict(profile="p1", snapshot="snap", records=json.dumps(dict(width=8, contract=BASE, samples=samples)))
        status, result = view.get("/api/v1/signal-validity", query)
        self.assertEqual(status, 200)
        rows = result["data"]["rows"]
        self.assertEqual((rows[1]["obligationRef"], rows[1]["status"]), ("hold", "unknown"))
        self.assertEqual((rows[4]["obligationRef"], rows[4]["status"]), ("hold", "fail"))
        self.assertEqual(result["data"]["aggregate"], "fail")

    def test_endpoint_scope_and_capability_static_checks(self):
        from types import SimpleNamespace
        from sael.server.api_read import View
        import json
        view = View.__new__(View)
        view.model = SimpleNamespace(profile="p1", anchor_spans={}, diagnostics=[])
        view.snapshot = "snap"
        view.key = b"test"
        view.records = {}
        view.denied = set()
        samples = [{"eventRef": "e1", "signals": {"rd_valid": "1", "rd_data": "10100101"}}]

        def call(**extra):
            body = dict(width=8, contract=BASE, samples=samples, **extra)
            return view.get("/api/v1/signal-validity", dict(profile="p1", snapshot="snap", records=json.dumps(body)))

        status, result = call(domainRef="clk", phase="post", capabilities=["value", "hold"])
        self.assertEqual(status, 200)
        self.assertEqual([(r["obligationRef"], r["status"]) for r in result["data"]["rows"]],
                         [("value", "pass"), ("hold", "unknown"), ("dc", "not_applicable")])
        status, result = call(domainRef="clk", phase="pre")
        self.assertEqual(status, 200)
        self.assertEqual(result["data"]["aggregate"], "not_run")
        self.assertIn({"stage": "phase", "reason": "phase differs from contract", "obligationId": None},
                      result["data"]["diagnostics"])
        status, result = call(capabilities=["value"])
        self.assertIn({"stage": "capability", "reason": "hold is not supported by the profile", "obligationId": "hold"},
                      result["data"]["diagnostics"])
        self.assertEqual(call(capabilities=["unknown-kind"])[0], 422)

    def test_value_without_expected_value_is_unknown(self):
        c = copy.deepcopy(BASE)
        c["obligations"][0]["expectation"] = {"kind": "literal"}
        self.assertEqual(run("value", {"rd_valid": "1", "rd_data": "10100101"}, contract=c)["status"], "unknown")

    def test_older_revision_evidence_is_stale(self):
        contract = sv.parse_contract(BASE, 8)
        row = run("value", {"rd_valid": "1", "rd_data": "10100101"})
        self.assertEqual(sv.mark_stale(row, contract)["status"], "pass")
        old = dict(row, contractRef="SV-FIFO-008@0")
        stale = sv.mark_stale(old, contract)
        self.assertEqual((stale["status"], sv.aggregate([stale, {"status": "pass"}])), ("stale", "incomplete"))

    def test_sample_narrower_than_compared_range_is_unknown(self):
        c = copy.deepcopy(BASE)
        c["bitRanges"] = [[7, 4]]
        c["obligations"][0]["expectation"] = {"kind": "literal", "value": "1010"}
        self.assertEqual(run("value", {"rd_valid": "1", "rd_data": "1010"}, contract=c)["status"], "unknown")


if __name__ == "__main__":
    unittest.main()

class LargeRangeTest(unittest.TestCase):
    def test_large_intervals_do_not_expand_to_individual_bits(self):
        c = copy.deepcopy(BASE)
        c["bitRanges"] = [[10**12 - 1, 0]]
        c["obligations"][0]["expectation"] = {"kind": "unknown"}
        self.assertEqual(sv.parse_contract(c, 10**12).bitRanges, ((10**12 - 1, 0),))
        c["bitRanges"].append([4, 3])
        with self.assertRaises(sv.ContractError):
            sv.parse_contract(c, 10**12)
