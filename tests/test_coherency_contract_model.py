import copy
import unittest

import coherency_contract
import model_loader

IDS = dict(snapshotId="S1", profileId="P1")
SCOPE = dict(instancePath="I1", sourceAnchorRefs=["AN1"], recordClass="rtl_extracted", approvalState="candidate")


def doc():
    d = base_doc()
    for section in ("models", "lineStates", "operations", "litmus"):
        for item in d[section]:
            item.update(SCOPE)
    return d


def base_doc():
    return dict(
        version="0.22-candidate", **IDS,
        models=[dict(id="M1", **IDS, protocolRef="PROTO", lineBytes=64, agentRefs=["A0", "A1"],
                     stateRefs=[dict(id="I", permission="none"), dict(id="S", permission="read"),
                                dict(id="M", permission="write")],
                     transientStates=[], snoopResponses=[],
                     invariants=[dict(id="INV1")], transitions=[dict(id="T1")], orderingModelRef="ORD")],
        lineStates=[dict(id="LS1", **IDS, lineRef="L0", agentRef="A0", stateRef="M", owner="A0",
                         sharers=[], dirty=True, transientRefs=[])],
        operations=[dict(id="OP1", **IDS, kind="write", lineRef="L0", requesterRef="A1",
                         phase="request", permissionEffects=[dict(effect="x")],
                         dataSourceRule=dict(src="owner"))],
        litmus=[dict(id="LT1", **IDS, initialState=dict(x=0), agentPrograms=dict(A0=["st x 1"]),
                     barriers=[], allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[], assumptions=["a"])],
    )


class CoherencyContractTest(unittest.TestCase):
    def check(self, mutate):
        d = doc()
        mutate(d)
        return model_loader.load_coherency_candidate(d)

    def test_valid_document(self):
        r = model_loader.load_coherency_candidate(doc())
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["unknown"], [])

    def test_unknown_is_reported_not_filled(self):
        def m(d):
            d["models"][0]["lineBytes"] = "unknown"
            d["lineStates"][0]["dirty"] = "unknown"
            d["litmus"][0]["allowedOutcomes"] = "unknown"
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertEqual(sorted(r["unknown"]), ["$.lineStates[0].dirty", "$.litmus[0].allowedOutcomes",
                                                 "$.models[0].lineBytes"])

    def test_unknown_id_fields_are_valid_and_reported(self):
        d = doc()
        d["models"][0]["orderingModelRef"] = "unknown"
        d["lineStates"][0]["stateRef"] = "unknown"
        d["operations"][0]["phase"] = "unknown"
        result = model_loader.load_coherency_candidate(d)
        self.assertTrue(result["ok"], result)
        self.assertEqual(sorted(result["unknown"]), ["$.lineStates[0].stateRef", "$.models[0].orderingModelRef",
                                                     "$.operations[0].phase"])

    def test_missing_required_field_rejected(self):
        for section, key in (("models", "orderingModelRef"), ("lineStates", "sharers"),
                             ("operations", "dataSourceRule"), ("litmus", "assumptions")):
            with self.subTest(key=key):
                self.assertFalse(self.check(lambda d: d[section][0].pop(key))["ok"])

    def test_boundary_and_type_errors(self):
        for mutate in (lambda d: d["models"][0].update(lineBytes=0),
                       lambda d: d["models"][0].update(lineBytes="64"),
                       lambda d: d["models"][0].update(agentRefs=["A0", "A0"]),
                       lambda d: d["lineStates"][0].update(dirty="yes"),
                       lambda d: d["litmus"][0].update(agentPrograms={}),
                       lambda d: d["models"][0].update(extra=1),
                       lambda d: d.update(version="1")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_snapshot_and_profile_mismatch_rejected(self):
        for key in ("snapshotId", "profileId"):
            r = self.check(lambda d: d["operations"][0].update({key: "OTHER"}))
            self.assertFalse(r["ok"])
            self.assertIn(key, r["errors"][0])

    def test_undefined_references_rejected(self):
        for mutate in (lambda d: d["lineStates"][0].update(agentRef="A9"),
                       lambda d: d["lineStates"][0].update(stateRef="E"),
                       lambda d: d["lineStates"][0].update(owner="A9"),
                       lambda d: d["lineStates"][0].update(sharers=["A9"]),
                       lambda d: d["operations"][0].update(requesterRef="A9")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_duplicate_id_rejected(self):
        r = self.check(lambda d: d["operations"][0].update(id="M1"))
        self.assertFalse(r["ok"])

    def test_missing_instance_and_anchor_reported_unknown(self):
        def m(d):
            d["models"][0].pop("instancePath")
            d["operations"][0].pop("sourceAnchorRefs")
            d["litmus"][0]["sourceAnchorRefs"] = []
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertEqual(sorted(r["unknown"]), ["$.litmus[0].sourceAnchorRefs", "$.models[0].instancePath",
                                                 "$.operations[0].sourceAnchorRefs"])

    def test_instance_and_anchor_resolution(self):
        ok = model_loader.load_coherency_candidate(doc(), known_instance_ids={"I1"}, known_anchor_ids={"AN1"})
        self.assertTrue(ok["ok"], ok)
        bad_inst = model_loader.load_coherency_candidate(doc(), known_instance_ids={"I2"})
        self.assertFalse(bad_inst["ok"])
        self.assertIn("instancePath", bad_inst["errors"][0])
        bad_anchor = model_loader.load_coherency_candidate(doc(), known_anchor_ids=set())
        self.assertFalse(bad_anchor["ok"])
        self.assertIn("sourceAnchorRefs", bad_anchor["errors"][0])

    def test_malformed_instance_and_anchor_rejected(self):
        for mutate in (lambda d: d["models"][0].update(instancePath=""),
                       lambda d: d["models"][0].update(sourceAnchorRefs=["AN1", "AN1"]),
                       lambda d: d["models"][0].update(sourceAnchorRefs="AN1")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_approval_state_and_record_class_are_required_enums(self):
        for key in ("approvalState", "recordClass"):
            with self.subTest(key=key):
                self.assertFalse(self.check(lambda d: d["lineStates"][0].pop(key))["ok"])
        for mutate in (lambda d: d["lineStates"][0].update(approvalState="approved_by_ai"),
                       lambda d: d["lineStates"][0].update(recordClass="mixed")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_approved_and_each_record_class_accepted(self):
        for approval in ("candidate", "approved"):
            for record_class in ("intent", "rtl_extracted", "plan", "evidence"):
                with self.subTest(approval=approval, record_class=record_class):
                    r = self.check(lambda d: [item.update(approvalState=approval, recordClass=record_class)
                                              for section in ("lineStates", "operations") for item in d[section]])
                    self.assertTrue(r["ok"], r)

    def test_snoop_transient_and_barrier_fields_described(self):
        def m(d):
            d["models"][0].update(transientStates=["IS_D"], snoopResponses=["ACK", "DATA"])
            d["operations"][0].update(kind="snoop", snoopResponse="DATA")
            d["litmus"][0]["barriers"] = [dict(id="B1", kind="full", targets=["L0"], observationOrder="global")]
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["unknown"], [])

    def test_undeclared_snoop_or_barrier_shape_rejected(self):
        for mutate in (lambda d: d["operations"][0].update(snoopResponse=["DATA"]),
                       lambda d: d["models"][0].update(snoopResponses=["DATA", "DATA"]),
                       lambda d: d["litmus"][0].update(barriers=[dict(id="B1", kind="full", targets=["L0"])]),
                       lambda d: d["litmus"][0].update(barriers=[dict(id="B1", kind="full", targets=["L0"],
                                                                      observationOrder="global", extra=1)])):
            self.assertFalse(self.check(mutate)["ok"])

    def test_owner_null_is_no_owner_and_unknown_is_reported(self):
        r = self.check(lambda d: d["lineStates"][0].update(owner=None))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["unknown"], [])
        r = self.check(lambda d: d["lineStates"][0].update(owner="unknown"))
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["unknown"], ["$.lineStates[0].owner"])

    def test_references_without_models_are_unknown_not_ok_silently(self):
        def m(d):
            d["models"] = []
            d["lineStates"][0].update(agentRef="A9", stateRef="ZZ")
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertEqual(sorted(r["unknown"]), ["$.lineStates[0].agentRef", "$.lineStates[0].owner",
                                                 "$.lineStates[0].stateRef", "$.operations[0].requesterRef"])

    def test_owner_or_sharer_without_models_is_unknown(self):
        def m(d):
            d["models"] = []
            d["lineStates"][0].update(owner="A0", sharers=["A1"])
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertIn("$.lineStates[0].owner", r["unknown"])

    def test_candidate_passes_analysis_path(self):
        d = doc()
        d["models"][0]["invariants"] = [dict(id="O", kind="single_owner", adopted=True)]
        d["lineStates"].append(dict(d["lineStates"][0], id="LS2", agentRef="A1", owner="A1"))
        self.assertTrue(model_loader.load_coherency_candidate(d)["ok"])
        findings = coherency_contract.analyze_candidate(d)["models"][0]["analysis"]["lineCoherence"]["invariants"]
        self.assertEqual(findings, [dict(invariant="O", kind="single_owner", status="violation",
                                         lineRef="L0", agents=["A0", "A1"])])

    def test_state_refs_must_be_objects_with_permission(self):
        for mutate in (lambda d: d["models"][0].update(stateRefs=["I", "S", "M"]),
                       lambda d: d["models"][0]["stateRefs"].append(dict(id="X", permission="rw")),
                       lambda d: d["models"][0]["stateRefs"].append(dict(id="X")),
                       lambda d: d["models"][0]["stateRefs"].append(dict(id="I", permission="none"))):
            self.assertFalse(self.check(mutate)["ok"])

    def test_unknown_permission_is_accepted_and_reported_by_analysis(self):
        d = doc()
        d["models"][0]["stateRefs"][1]["permission"] = "unknown"
        d["models"][0]["invariants"] = []
        r = model_loader.load_coherency_candidate(d)
        self.assertTrue(r["ok"], r)
        codes = {f["code"] for f in coherency_contract.check_model(d["models"][0])}
        self.assertEqual(codes, {"PERMISSION_UNKNOWN"})

    def test_line_state_stateref_resolves_against_state_ids(self):
        self.assertTrue(self.check(lambda d: d["lineStates"][0].update(stateRef="I"))["ok"])
        self.assertFalse(self.check(lambda d: d["lineStates"][0].update(stateRef="Q"))["ok"])

    def test_transient_refs_must_be_declared_by_model(self):
        def declare(d, names):
            d["models"][0]["transientStates"] = names
        self.assertTrue(self.check(lambda d: (declare(d, ["IS_D"]),
                                              d["lineStates"][0].update(transientRefs=["IS_D"])))["ok"])
        r = self.check(lambda d: (declare(d, ["IS_D"]), d["lineStates"][0].update(transientRefs=["MI_A"])))
        self.assertFalse(r["ok"])
        self.assertIn("transientRefs", r["errors"][0])
        r = self.check(lambda d: (declare(d, "unknown"), d["lineStates"][0].update(transientRefs=["MI_A"])))
        self.assertTrue(r["ok"], r)
        self.assertIn("$.lineStates[0].transientRefs", r["unknown"])
        self.assertIn("$.models[0].transientStates", r["unknown"])

    def test_normal_candidate_runs_through_analysis_without_error(self):
        d = doc()
        d["models"][0]["invariants"] = [dict(id="W", kind="single_writer", adopted=True)]
        d["lineStates"][0].update(stateRef="M", dirty=True)
        self.assertTrue(model_loader.load_coherency_candidate(d)["ok"])
        result = coherency_contract.analyze_candidate(d)
        analysis = result["models"][0]["analysis"]
        self.assertEqual(coherency_contract.check_model(d["models"][0]), [])
        self.assertEqual([f["status"] for f in analysis["lineCoherence"]["invariants"]], ["unknown"])
        self.assertEqual(analysis["lineCoherence"]["invariants"][0]["reason"], "agent line state missing")

    def test_missing_agent_line_state_is_unknown_not_pass(self):
        for kind in ("single_writer", "single_owner"):
            with self.subTest(kind=kind):
                d = doc()
                d["models"][0]["invariants"] = [dict(id="X", kind=kind, adopted=True)]
                d["lineStates"][0].update(owner="A0")
                findings = coherency_contract.analyze_candidate(d)["models"][0]["analysis"]["lineCoherence"]["invariants"]
                self.assertEqual([f["status"] for f in findings], ["unknown"])
                self.assertEqual(findings[0]["reason"], "agent line state missing")

    def test_all_agent_line_states_present_passes(self):
        d = doc()
        d["models"][0]["invariants"] = [dict(id="O", kind="single_owner", adopted=True)]
        d["lineStates"].append(dict(d["lineStates"][0], id="LS2", agentRef="A1", stateRef="I", owner="A0"))
        findings = coherency_contract.analyze_candidate(d)["models"][0]["analysis"]["lineCoherence"]["invariants"]
        self.assertEqual([f["status"] for f in findings], ["pass"])

    def test_input_not_mutated(self):
        d = doc()
        before = copy.deepcopy(d)
        model_loader.load_coherency_candidate(d)
        self.assertEqual(d, before)


if __name__ == "__main__":
    unittest.main()
