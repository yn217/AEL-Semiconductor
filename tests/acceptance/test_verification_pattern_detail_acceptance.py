"""docs/56 7, 9.5 acceptance (#400): V56-AT-01..05 and VPD-D01..D06.

Expected values come from examples/sync_fifo/specs/fifo.md (REQ-FIFO-003/004/007 table)
and tests/contracts/*.json, never from product output. Tests that need product behavior
that does not exist yet fail explicitly (no skip/xfail).
"""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader
import reviews
import verification_pattern_detail as vpd
from api_read import View
from checkpoint_evidence import CheckpointEvidence

CONTRACTS = ROOT / "tests/contracts"
ORACLES = {c["id"]: c for c in json.loads(
    (CONTRACTS / "verification-evidence-oracles.json").read_text("utf8"))["cases"]}
DOMAIN = {c["id"]: c for c in json.loads(
    (CONTRACTS / "verification-domain-detail-cases.json").read_text("utf8"))["cases"]}
DEPTH = 8


def spec_oracle(pre, wr_en, rd_en, depth=DEPTH):
    """REQ-FIFO-007 table transcribed independently of the RTL and the product."""
    full, empty = pre == depth, pre == 0
    wr = int(bool(wr_en) and not full)
    rd = int(bool(rd_en) and not empty)
    return {"wr_accept": wr, "rd_accept": rd, "postOccupancy": pre + wr - rd}


def bypass_mutant(pre, wr_en, rd_en, depth=DEPTH):
    """Fault model: write accepted on Full when a read happens in the same edge."""
    out = spec_oracle(pre, wr_en, rd_en, depth)
    if pre == depth and wr_en and rd_en:
        out["wr_accept"], out["postOccupancy"] = 1, depth
    return out


def fifo_pattern(**kw):
    cps = [("CP1", "sample", "wr_accept=0", "wr_accept"), ("CP2", "post", "wr_ptr保持", "wr_ptr"),
           ("CP3", "post", "occupancy=8", "occupancy"), ("CP4", "post", "memory非更新", "mem")]
    p = {"id": "VP-FULL", "lifecycle": "draft", "requirements": ["REQ-3"],
         "preconditions": [{"id": "PRE1", "text": "rst_n=1, occupancy=8, rd_en=0"}],
         "stimulus": [{"id": "S1", "event": "posedge clk", "repeat": 3, "action": "wr_en=1"}],
         "expected": [{"id": i, "stimulusRef": "S1", "timing": t, "expected": e, "observables": [o],
                       "obligationRefs": ["OB-" + i]} for i, t, e, o in cps]}
    p.update(kw)
    return p


OBLIGATIONS = {"OB-" + i: {"requirementId": "REQ-3"} for i in ("CP1", "CP2", "CP3", "CP4")}


def codes(result):
    return {d["code"] for d in result["diagnostics"]}


def run(name, results, *, profile="default", provenance="tool"):
    return dict(id=name, runId=name, profileId=profile, provenance=provenance,
                results=[dict(patternId="VP-FULL", checkpointId=cp, status=st, reason="r", artifactId="ART-LOG")
                         for cp, st in results])


def evidence(runs, states, profile="default"):
    return CheckpointEvidence(SimpleNamespace(by_kind={"EvidenceRun": runs}, runs=states, profile=profile))


def product_fn(name):
    fn = getattr(vpd, name, None)
    if fn is None:
        raise AssertionError(f"verification_pattern_detail.{name} is not implemented (docs/56 9.4/9.5)")
    return fn


class AcceptanceTests(unittest.TestCase):
    # V56-AT-01 / VPD-D01 / VPD-D02: independent oracle
    def test_at01_full_fifo_four_separate_checkpoints(self):
        p = fifo_pattern()
        ids = [c["id"] for c in p["expected"]]
        self.assertEqual(len(set(ids)), 4)
        self.assertEqual(len({c["observables"][0] for c in p["expected"]}), 4)
        self.assertEqual(vpd.inspect_pattern(p, OBLIGATIONS, evidence={i: "pass" for i in ids})["status"], "checked")
        missing = vpd.inspect_pattern(p, OBLIGATIONS, evidence={"CP1": "pass"})
        self.assertEqual([d["subject"] for d in missing["diagnostics"] if d["code"] == "missing-evidence"],
                         ["CP2", "CP3", "CP4"])

    def test_at01_oracle_matches_contract_and_detects_mutant(self):
        case = ORACLES["VPD-D02"]
        i = case["input"]
        self.assertEqual(spec_oracle(i["preOccupancy"], i["wr_en"], i["rd_en"], i["depth"]), case["expected"])
        self.assertNotEqual(bypass_mutant(8, 1, 1), case["expected"])

    def test_d01_full_without_read_holds_occupancy(self):
        self.assertEqual(spec_oracle(8, 1, 0), {"wr_accept": 0, "rd_accept": 0, "postOccupancy": 8})
        occ = 8
        for _ in range(3):
            occ = spec_oracle(occ, 1, 0)["postOccupancy"]
        self.assertEqual(occ, 8)
        self.assertEqual(spec_oracle(7, 1, 0)["postOccupancy"], 8)
        self.assertEqual(DOMAIN["VPD-D01"]["assertion"], "Full readなしoccupancy=8保持")

    def test_d02_full_simultaneous_read_gives_seven(self):
        self.assertEqual(spec_oracle(8, 1, 1), {"wr_accept": 0, "rd_accept": 1, "postOccupancy": 7})
        self.assertEqual(spec_oracle(4, 1, 1)["postOccupancy"], 4)
        self.assertEqual(bypass_mutant(8, 1, 1)["postOccupancy"], 8)

    def test_d01_product_path_full_write_only_holds_eight(self):
        def observe(model):
            occ, obs = 8, {"CP1": {}, "CP2": {}, "CP3": {}, "CP4": {}}
            for i in (1, 2, 3):
                o = model(occ, 1, 0)
                obs["CP1"][i], obs["CP3"][i] = o["wr_accept"], o["postOccupancy"]
                obs["CP2"][i] = obs["CP4"][i] = {"before": occ, "after": o["postOccupancy"]}
                occ = o["postOccupancy"]
            return obs
        ok = vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, observe(spec_oracle), "all")
        self.assertEqual(ok["status"], "pass")
        self.assertEqual([c["id"] for c in ok["checkpoints"]], ["CP1", "CP2", "CP3", "CP4"])

        def drop_one(pre, wr, rd, depth=DEPTH):
            out = spec_oracle(pre, wr, rd, depth)
            out["postOccupancy"] = pre - 1 if pre == depth else out["postOccupancy"]
            return out
        bad = vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, observe(drop_one), "all")
        self.assertEqual(bad["status"], "fail")
        self.assertEqual({c["id"]: c["status"] for c in bad["checkpoints"]}["CP3"], "fail")
        lost = observe(spec_oracle)
        del lost["CP3"][2]
        self.assertEqual(vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, lost, "all")["status"], "incomplete")

    def test_d02_product_path_full_with_read_gives_seven(self):
        def observe(model):
            o = model(8, 1, 1)
            return {"CP1": {1: o["wr_accept"]}, "CP2": {1: o["rd_accept"]}, "CP3": {1: o["postOccupancy"]}}
        ok = vpd.evaluate_pattern(vpd.FULL_READ_WRITE, observe(spec_oracle), "all")
        self.assertEqual(ok["status"], "pass")
        bad = vpd.evaluate_pattern(vpd.FULL_READ_WRITE, observe(bypass_mutant), "all")
        self.assertEqual(bad["status"], "fail")
        by = {c["id"]: c["status"] for c in bad["checkpoints"]}
        self.assertEqual((by["CP1"], by["CP3"]), ("fail", "fail"))

    def test_at01_pointer_and_memory_checkpoints_fail_on_leak(self):
        def step(st, wr_en, rd_en, fault=None):
            o = spec_oracle(st["occ"], wr_en, rd_en)
            mem, wptr = list(st["mem"]), st["wptr"]
            if o["wr_accept"]:
                mem[wptr], wptr = "new", (wptr + 1) % DEPTH
            if fault and st["occ"] == DEPTH and wr_en:
                if fault == "ptr":
                    wptr = (wptr + 1) % DEPTH
                else:
                    mem[wptr] = "leak"
            return dict(occ=o["postOccupancy"], wptr=wptr, mem=tuple(mem), wr=o["wr_accept"])

        def observe(fault=None):
            st = dict(occ=DEPTH, wptr=3, mem=tuple(f"old{i}" for i in range(DEPTH)))
            obs = {"CP1": {}, "CP2": {}, "CP3": {}, "CP4": {}}
            for i in (1, 2, 3):
                nxt = step(st, 1, 0, fault)
                obs["CP1"][i] = nxt["wr"]
                obs["CP2"][i] = {"before": st["wptr"], "after": nxt["wptr"]}
                obs["CP3"][i] = nxt["occ"]
                obs["CP4"][i] = {"before": st["mem"], "after": nxt["mem"]}
                st = nxt
            return obs

        ok = vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, observe(), "all")
        self.assertEqual({c["id"]: c["status"] for c in ok["checkpoints"]},
                         {"CP1": "pass", "CP2": "pass", "CP3": "pass", "CP4": "pass"})
        ptr = vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, observe("ptr"), "all")
        self.assertEqual(ptr["status"], "fail")
        self.assertEqual({c["id"]: c["status"] for c in ptr["checkpoints"]},
                         {"CP1": "pass", "CP2": "fail", "CP3": "pass", "CP4": "pass"})
        mem = vpd.evaluate_pattern(vpd.FULL_WRITE_ONLY, observe("mem"), "all")
        self.assertEqual(mem["status"], "fail")
        self.assertEqual({c["id"]: c["status"] for c in mem["checkpoints"]},
                         {"CP1": "pass", "CP2": "pass", "CP3": "pass", "CP4": "fail"})

    # V56-AT-02: missing / mismatch / unknown stay distinct
    def test_at02_missing_mismatch_unknown_distinct(self):
        runs = [run("R1", [("CP1", "pass"), ("CP2", "fail"), ("CP3", "inconclusive"), ("CP4", "not_run")])]
        ev = evidence(runs, {"R1": "current"})
        states = {cp: ev.page("VP-FULL", cp)["state"] for cp in ("CP1", "CP2", "CP3", "CP4")}
        self.assertEqual(states, {"CP1": "pass", "CP2": "fail", "CP3": "inconclusive", "CP4": "not_run"})
        self.assertEqual(ev.page("VP-FULL", "CPX")["state"], "not_run")
        p = fifo_pattern()
        ids = {c["id"] for c in p["expected"]}
        unsupplied = vpd.inspect_pattern(p, OBLIGATIONS)
        empty = vpd.inspect_pattern(p, OBLIGATIONS, evidence={})
        self.assertEqual((unsupplied["status"], unsupplied["evidence"]), ("unknown", "unknown"))
        self.assertNotIn("missing-evidence", codes(unsupplied))
        self.assertEqual({d["subject"] for d in empty["diagnostics"] if d["code"] == "missing-evidence"}, ids)

    # V56-AT-03: spec <-> code <-> evidence navigation
    def test_at03_bidirectional_navigation(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        view = View(model)

        def get(route, **params):
            params.setdefault("profile", model.profile)
            params.setdefault("snapshot", view.snapshot)
            return view.get("/api/v1/" + route, params)

        code, forward = get("trace", entity="REQ-FIFO-003-A", direction="out")
        self.assertEqual(code, 200)
        by_rel = {link["relation"]: link for link in forward["data"]["links"]}
        code, back = get("trace", artifact="ART-RTL", line="26", column="3")
        self.assertEqual(code, 200)
        self.assertEqual(back["data"]["links"][0]["targetId"], "REQ-FIFO-003-A")
        self.assertIn("implemented_by", by_rel)
        code, checks = get("trace", entity=by_rel["verified_by"]["targetId"], fieldId="CP-01", direction="out")
        self.assertEqual(code, 200)
        self.assertTrue(any(link["relation"] == "observed_by" for link in checks["data"]["links"]))
        ev = evidence([run("R1", [("CP1", "pass")])], {"R1": "current"})
        self.assertEqual(ev.page("VP-FULL", "CP1")["items"][0]["artifactId"], "ART-LOG")
        self.assertEqual(get("trace", entity="REQ-NOPE")[0], 404)
        self.assertEqual(get("trace", artifact="ART-RTL", line="26", column="46")[1]["data"]["links"], [])

    def test_at03_evidence_back_to_checkpoint_requirement_and_code(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        observed = next(r for r in model.records.values()
                        if r.get("kind") == "Trace" and r.get("relation") == "observed_by"
                        and r["from"]["id"] == "VP-FIFO-003-01" and r["from"].get("fieldId") == "CP-01")
        model.records["RUN-FIFO-1"] = dict(id="RUN-FIFO-1", kind="EvidenceRun", title="FIFO run")
        model.records["TR-EVID-1"] = dict(observed, id="TR-EVID-1", relation="evidenced_by",
                                          to=dict(id="RUN-FIFO-1"))
        model.records["RUN-ORPHAN"] = dict(id="RUN-ORPHAN", kind="EvidenceRun", title="orphan run")
        view = View(model)

        def get(route, **params):
            params.setdefault("profile", model.profile)
            params.setdefault("snapshot", view.snapshot)
            return view.get("/api/v1/" + route, params)

        code, ev_back = get("trace", entity="RUN-FIFO-1", direction="in")
        self.assertEqual(code, 200)
        direct = [l for l in ev_back["data"]["links"] if l["direct"]]
        self.assertEqual([(l["relation"], l["targetId"], l.get("targetFieldId")) for l in direct],
                         [("evidenced_by", "VP-FIFO-003-01", "CP-01")])
        code, pat_back = get("trace", entity="VP-FIFO-003-01", direction="in")
        self.assertEqual(code, 200)
        self.assertIn(("verified_by", "REQ-FIFO-003-A"),
                      [(l["relation"], l["targetId"]) for l in pat_back["data"]["links"]])
        code, req_fwd = get("trace", entity="REQ-FIFO-003-A", direction="out")
        self.assertEqual(code, 200)
        self.assertIn(("implemented_by", "ART-RTL"),
                      [(l["relation"], l["targetId"]) for l in req_fwd["data"]["links"]])
        code, orphan = get("trace", entity="RUN-ORPHAN", direction="in")
        self.assertEqual((code, orphan["data"]["links"]), (200, []))
        self.assertEqual(get("trace", entity="RUN-NOPE", direction="in")[0], 404)

    def test_at03_pattern_checkpoint_chain_both_directions_and_broken_link(self):
        model = model_loader.load(ROOT / "examples/sync_fifo")
        obligations = {k: v for k, v in model.records.items() if v.get("kind") == "VerificationObligation"}

        def forward(pattern):
            return {c["id"]: [obligations[r]["requirementId"] if r in obligations else None
                              for r in c["obligationRefs"]] for c in pattern["expected"]}

        def backward(requirement, patterns):
            return sorted((pid, c["id"]) for pid, p in patterns.items() for c in p["expected"]
                          for r in c["obligationRefs"]
                          if r in obligations and obligations[r]["requirementId"] == requirement)

        pattern = model.records["VP-FIFO-003-01"]
        patterns = {"VP-FIFO-003-01": pattern}
        self.assertEqual(forward(pattern)["CP-01"], ["REQ-FIFO-003-A"])
        self.assertIn(("VP-FIFO-003-01", "CP-01"), backward("REQ-FIFO-003-A", patterns))
        broken = dict(pattern, expected=[dict(pattern["expected"][0], obligationRefs=["OB-NOPE"])])
        self.assertEqual(forward(broken)["CP-01"], [None])
        self.assertEqual(backward("REQ-FIFO-003-A", {"VP-FIFO-003-01": broken}), [])
        self.assertIn("unknown-obligation", codes(vpd.inspect_pattern(broken, obligations)))

    # V56-AT-04: no mixing of snapshot/profile evidence
    def test_at04_other_profile_and_stale_snapshot_not_mixed(self):
        runs = [run("CUR", [("CP1", "pass")]),
                run("OTH", [("CP2", "pass")], profile="other"),
                run("OLD", [("CP3", "pass")])]
        ev = evidence(runs, {"CUR": "current", "OTH": "current", "OLD": "stale"})
        self.assertEqual(ev.page("VP-FULL", "CP1")["state"], "pass")
        self.assertEqual(ev.page("VP-FULL", "CP2")["state"], "other_profile")
        self.assertEqual(ev.page("VP-FULL", "CP2")["currentCount"], 0)
        old = ev.page("VP-FULL", "CP3")
        self.assertEqual((old["state"], old["currentCount"]), ("stale", 0))
        both = evidence([run("A", [("CP1", "pass")]), run("B", [("CP1", "pass")])],
                        {"A": "current", "B": "current"})
        self.assertEqual(both.page("VP-FULL", "CP1")["state"], "multiple")

    # V56-AT-05: not-run and DEMO are not results
    def test_at05_demo_and_not_run_excluded(self):
        runs = [run("DEMO", [("CP1", "pass"), ("CP2", "pass")], provenance="synthetic"),
                run("REAL", [("CP2", "pass"), ("CP3", "not_run")])]
        ev = evidence(runs, {"DEMO": "demo", "REAL": "current"})
        self.assertEqual((ev.page("VP-FULL", "CP1")["state"], ev.page("VP-FULL", "CP1")["currentCount"]), ("demo", 0))
        self.assertEqual((ev.page("VP-FULL", "CP2")["state"], ev.page("VP-FULL", "CP2")["currentCount"]), ("pass", 1))
        self.assertEqual(ev.page("VP-FULL", "CP3")["state"], "not_run")
        status = product_fn("aggregate_pattern_status")
        self.assertEqual(status(["demo", "pass", "pass", "pass"]), "incomplete")
        self.assertEqual(status(["pass", "pass", "pass", "pass"]), "pass")

    # VPD-D03
    def test_d03_one_unevaluated_mandatory_checkpoint_is_incomplete(self):
        status = product_fn("aggregate_pattern_status")
        self.assertEqual(status(ORACLES["VPD-D03"]["input"]["mandatory"]),
                         ORACLES["VPD-D03"]["expected"]["patternStatus"])
        self.assertEqual(status(["pass"] * 4), "pass")
        self.assertEqual(status(["pass", "pass", "fail", "not_run"]), "fail")
        self.assertEqual(status(["NA", "NA"]), "NA")

    # VPD-D04
    def test_d04_cycle_and_unknown_step_rejected(self):
        p = fifo_pattern()
        p["stimulus"].append({"id": "S2", "event": "e", "repeat": 1, "action": "x"})
        good = [{"stepRef": "S1", "domainRef": "clk"}, {"stepRef": "S2", "domainRef": "clk", "dependsOn": ["S1"]}]
        self.assertTrue({"dependency-cycle", "unknown-step"}.isdisjoint(
            codes(vpd.inspect_pattern(p, OBLIGATIONS, schedule=good))))
        cyc = [{"stepRef": "S1", "dependsOn": ["S2"]}, {"stepRef": "S2", "dependsOn": ["S1"]}]
        r = vpd.inspect_pattern(p, OBLIGATIONS, schedule=cyc)
        self.assertIn("dependency-cycle", codes(r))
        self.assertEqual(r["status"], "invalid")
        unk = [{"stepRef": "S1", "dependsOn": ["S9"]}, {"stepRef": "S2"}]
        self.assertIn("unknown-step", codes(vpd.inspect_pattern(p, OBLIGATIONS, schedule=unk)))
        base = {"domainRef": "clk", "eventRef": "e", "offset": 0, "repeat": 1}
        detail = {"stepSchedules": [{"stepRef": "A", "dependsOn": ["B"], **base},
                                    {"stepRef": "B", "dependsOn": ["A", "Z"], **base}]}
        found = {d["code"] for d in model_loader.inspect_pattern_detail(p, detail)["diagnostics"]}
        self.assertTrue({"dependency-cycle", "unknown-step"} <= found)

    # VPD-D05
    def test_d05_partial_repeat_does_not_pass_all_iterations(self):
        evaluate = product_fn("repeat_status")
        self.assertEqual(evaluate(3, [True, False, False]), "incomplete")
        self.assertEqual(evaluate(3, [True, True, True]), "pass")
        self.assertEqual(evaluate(3, [True, False, True]), "incomplete")
        self.assertEqual(evaluate(3, [True]), "incomplete")
        self.assertEqual(evaluate(3, []), "incomplete")
        self.assertEqual(evaluate(0, []), "unknown")
        self.assertEqual(evaluate(True, [True]), "unknown")

    def test_aggregate_pattern_status_edges(self):
        status = product_fn("aggregate_pattern_status")
        self.assertEqual(status([]), "unknown")
        self.assertEqual(status(["pass", "stale", "pass"]), "incomplete")
        self.assertEqual(status(["pass", "NA"]), "incomplete")
        self.assertEqual(status(["fail", "demo"]), "fail")
        self.assertEqual(status(["multiple", "pass"]), "incomplete")

    # VPD-D06
    def test_d06_tbd_expected_cannot_be_approved(self):
        for lifecycle in ("reviewed", "approved"):
            p = fifo_pattern(lifecycle=lifecycle)
            p["expected"][2]["expected"] = "TBD"
            r = vpd.inspect_pattern(p, OBLIGATIONS)
            self.assertIn("tbd-approved", codes(r))
            self.assertEqual(r["status"], "invalid")
        draft = fifo_pattern()
        draft["expected"][2]["expected"] = "TBD"
        self.assertNotIn("tbd-approved", codes(vpd.inspect_pattern(draft, OBLIGATIONS)))
        self.assertEqual(draft["expected"][2]["expected"], "TBD")
        self.assertNotIn("tbd-approved", codes(vpd.inspect_pattern(fifo_pattern(lifecycle="approved"), OBLIGATIONS)))

    def test_d06_approval_path_rejects_tbd_expected(self):
        def model_with(item):
            return SimpleNamespace(records={item["id"]: item}, profile="default", profiles={"default": {}},
                                   by_kind={"Review": []}, snapshot_id="SNAP",
                                   target_digest=lambda key: "DIG", review_sources_resolved=lambda key: True,
                                   review_dependencies=lambda key: [])
        body = dict(targetId="VP-FULL", targetDigest="DIG", decision="approved", reason="ok")
        with mock.patch.object(reviews.loader, "profiles", return_value=["default"]), \
                mock.patch.object(reviews.loader, "validate"), \
                mock.patch.object(reviews.loader, "digest", return_value="PD"):
            ok = reviews._review(model_with(fifo_pattern(kind="VerificationPattern")), body)
            self.assertEqual(ok["decision"], "approved")
            tbd = fifo_pattern(kind="VerificationPattern")
            tbd["expected"][2]["expected"] = "TBD"
            with self.assertRaisesRegex(ValueError, "TBD"):
                reviews._review(model_with(tbd), body)


if __name__ == "__main__":
    unittest.main()
