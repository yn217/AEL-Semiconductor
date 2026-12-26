import copy
import unittest

import model_loader

IDS = dict(snapshotId="S1", profileId="P1")
SCOPE = dict(instanceRef="I1", anchorRefs=["AN1"])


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
                     stateRefs=["I", "S", "M"], invariants=[dict(id="INV1")],
                     transitions=[dict(id="T1")], orderingModelRef="ORD")],
        lineStates=[dict(id="LS1", **IDS, lineRef="L0", agentRef="A0", stateRef="M", owner="A0",
                         sharers=[], dirty=True, transientRefs=[])],
        operations=[dict(id="OP1", **IDS, kind="write", lineRef="L0", requesterRef="A1",
                         phase="request", permissionEffects=[dict(effect="x")],
                         dataSourceRule=dict(src="owner"))],
        litmus=[dict(id="LT1", **IDS, initialState=dict(x=0), agentPrograms=dict(A0=["st x 1"]),
                     allowedOutcomes=[dict(r=1)], forbiddenOutcomes=[], assumptions=["a"])],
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
                       lambda d: d["operations"][0].update(requesterRef="A9")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_duplicate_id_rejected(self):
        r = self.check(lambda d: d["operations"][0].update(id="M1"))
        self.assertFalse(r["ok"])

    def test_missing_instance_and_anchor_reported_unknown(self):
        def m(d):
            d["models"][0].pop("instanceRef")
            d["operations"][0].pop("anchorRefs")
            d["litmus"][0]["anchorRefs"] = []
        r = self.check(m)
        self.assertTrue(r["ok"], r)
        self.assertEqual(sorted(r["unknown"]), ["$.litmus[0].anchorRefs", "$.models[0].instanceRef",
                                                 "$.operations[0].anchorRefs"])

    def test_instance_and_anchor_resolution(self):
        ok = model_loader.load_coherency_candidate(doc(), known_instance_ids={"I1"}, known_anchor_ids={"AN1"})
        self.assertTrue(ok["ok"], ok)
        bad_inst = model_loader.load_coherency_candidate(doc(), known_instance_ids={"I2"})
        self.assertFalse(bad_inst["ok"])
        self.assertIn("instanceRef", bad_inst["errors"][0])
        bad_anchor = model_loader.load_coherency_candidate(doc(), known_anchor_ids=set())
        self.assertFalse(bad_anchor["ok"])
        self.assertIn("anchorRefs", bad_anchor["errors"][0])

    def test_malformed_instance_and_anchor_rejected(self):
        for mutate in (lambda d: d["models"][0].update(instanceRef=""),
                       lambda d: d["models"][0].update(anchorRefs=["AN1", "AN1"]),
                       lambda d: d["models"][0].update(anchorRefs="AN1")):
            self.assertFalse(self.check(mutate)["ok"])

    def test_input_not_mutated(self):
        d = doc()
        before = copy.deepcopy(d)
        model_loader.load_coherency_candidate(d)
        self.assertEqual(d, before)


if __name__ == "__main__":
    unittest.main()
