import unittest

from sael.core.coherency_model_scope import load_scoped_coherency


def document():
    scope = dict(snapshotId="S", profileId="P", instancePath="IP", sourceAnchorRefs=["SPEC"],
                 recordClass="intent", approvalState="candidate")
    return dict(version="0.22-candidate", snapshotId="S", profileId="P",
                models=[dict(scope, id="MODEL", protocolRef="PROTO", lineBytes=64, agentRefs=["A"],
                             stateRefs=[dict(id="M", permission="write")], transientStates=[],
                             snoopResponses=[], invariants=[], transitions=[], orderingModelRef="ORD")],
                lineStates=[dict(scope, id="LINESTATE", lineRef="L", agentRef="A", stateRef="M",
                                 owner="A", sharers=[], dirty=False, transientRefs=[])],
                operations=[dict(scope, id="OP", kind="write", lineRef="L", requesterRef="A", phase="request",
                                 permissionEffects=[], dataSourceRule="unknown")],
                litmus=[dict(scope, id="LIT", initialState={}, agentPrograms=dict(A=["write"]), barriers=[],
                             allowedOutcomes=[], forbiddenOutcomes="unknown", assumptions=[])])


def catalog(id):
    return [dict(id=id, snapshotId="S", profileId="P")]


def check(doc, **kw):
    args = dict(snapshot="S", profile="P", anchors=catalog("SPEC"), instances=catalog("IP"))
    args.update(kw)
    return load_scoped_coherency(doc, **args)


class CoherencyModelScope375Test(unittest.TestCase):
    def test_foreign_instance_model_cannot_supply_agent_or_state(self):
        doc = document()
        other = dict(doc["models"][0], id="OTHER", instancePath="IP2",
                     agentRefs=["B"], stateRefs=[dict(id="X", permission="read")])
        doc["models"].append(other)
        doc["lineStates"][0].update(agentRef="B", stateRef="X", owner="B")
        result = check(doc, instances=catalog("IP") + catalog("IP2"))
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any("outside instance" in e for e in result["errors"]))

    def test_candidate_retains_separate_record_classes_and_unknowns(self):
        doc = document()
        doc["operations"][0]["recordClass"] = "rtl_extracted"
        result = check(doc)
        self.assertEqual(result["status"], "unknown")
        self.assertIn("$.operations[0].dataSourceRule", result["unknown"])
        self.assertEqual(result["document"]["operations"][0]["recordClass"], "rtl_extracted")
        self.assertEqual(result["document"]["models"][0]["recordClass"], "intent")
        result["document"]["models"][0]["lineBytes"] = 1
        self.assertEqual(doc["models"][0]["lineBytes"], 64)

    def test_scope_and_foreign_catalog_entries_do_not_resolve(self):
        self.assertEqual(check(document(), snapshot="S2")["status"], "invalid")
        self.assertEqual(check(document(), profile="P2")["status"], "invalid")
        anchors = catalog("SPEC")
        anchors[0]["profileId"] = "P2"
        result = check(document(), anchors=anchors)
        self.assertEqual(result["status"], "invalid")
        self.assertTrue(any("sourceAnchorRefs" in e for e in result["errors"]))

    def test_missing_catalog_is_unchecked_and_empty_catalog_is_invalid(self):
        self.assertIn("anchors: unchecked", check(document(), anchors=None)["unknown"])
        self.assertEqual(check(document(), anchors=[])["status"], "invalid")
        self.assertEqual(check(document(), instances=[])["status"], "invalid")

    def test_nested_unknown_permission_and_invalid_line_size(self):
        doc = document()
        doc["models"][0]["stateRefs"][0]["permission"] = "unknown"
        self.assertIn("$.models[0].stateRefs[0].permission", check(doc)["unknown"])
        doc["models"][0]["lineBytes"] = 0
        self.assertEqual(check(doc)["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
