"""#360 / docs/49 section 9.1: TestMode, ScanChain, MemoryTest candidate contract."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_loader

COMMON = dict(schemaVersion=1, revision=1, lifecycle="draft", owner="yn217", profileId="P1",
              baseSnapshotId="SNAP1", sourceAnchorRefs=["ANC-1"], componentRef="CMP-TOP", instancePath=["top"])
MODE = dict(COMMON, id="TM-1", title="scan", kind="TestMode", entryConditions=["test_mode=1"], exitConditions=[],
            clockRefs=["CLK-1"], resetRules=["rst_n low"], scanEnableRule="se=1 shifts",
            allowedFunctionalOperations=[])
CHAIN = dict(COMMON, id="SC-1", title="chain", kind="ScanChain", orderedElementRefs=["FF-1", "FF-2"],
             clockDomainRef="CLK-1", modeRef="TM-1")
MEM = dict(COMMON, id="MT-1", title="mbist", kind="MemoryTest", memoryRef="MEM-1", algorithmRef="ALG-1",
           coverageScope="all", startEvent="start", doneEvent="done", resultRule="fail flag", repairPolicy="none")


def run(*records, profile="P1", snapshot="SNAP1"):
    return model_loader.check_dft_records(records, profile, snapshot, known_ids={"CLK-1"})


def codes(result):
    return [f["code"] for f in result["findings"]]


class DftContract(unittest.TestCase):
    def test_chain_mode_cannot_cross_profile_snapshot_or_instance(self):
        for other in (dict(MODE, profileId="P2"), dict(MODE, baseSnapshotId="SNAP2")):
            self.assertIn("UNRESOLVED_REF", codes(run(other, CHAIN)))
        result = run(dict(MODE, instancePath=["other"]), CHAIN)
        self.assertIn("REF_INSTANCE_MISMATCH", codes(result))

    def test_valid_records_have_no_findings(self):
        result = run(MODE, CHAIN, MEM)
        self.assertEqual(result, dict(findings=[], undetermined=[]))

    def test_empty_list_is_specified_not_undetermined(self):
        self.assertEqual(run(MODE)["undetermined"], [])

    def test_markers_are_reported_undetermined(self):
        mem = dict(MEM, repairPolicy={"status": "not_applicable"}, doneEvent={"status": "unknown"})
        result = run(mem)
        self.assertEqual(result["findings"], [])
        self.assertEqual({(u["field"], u["status"]) for u in result["undetermined"]},
                         {("repairPolicy", "not_applicable"), ("doneEvent", "unknown")})

    def test_missing_field_is_schema_error_not_default(self):
        mem = copy.deepcopy(MEM)
        del mem["resultRule"]
        self.assertEqual(codes(run(mem)), ["SCHEMA"])

    def test_bad_values(self):
        for record in (dict(MODE, clockRefs="CLK-1"), dict(CHAIN, orderedElementRefs=[]),
                       dict(MEM, memoryRef=""), dict(MEM, extra=1), dict(MEM, memoryRef={"status": "zero"}),
                       dict(MEM, sourceAnchorRefs=[]), dict(MEM, instancePath=[])):
            self.assertEqual(codes(run(record)), ["SCHEMA"], record)

    def test_unknown_kind(self):
        self.assertEqual(codes(run(dict(MEM, kind="Other"))), ["UNKNOWN_KIND"])

    def test_profile_and_snapshot_mismatch(self):
        self.assertEqual(codes(run(MEM, profile="P2")), ["PROFILE_MISMATCH"])
        self.assertEqual(codes(run(MEM, snapshot="SNAP2")), ["STALE_SNAPSHOT"])

    def test_unresolved_references(self):
        result = run(dict(CHAIN, modeRef="TM-9", clockDomainRef="CLK-9"), MODE)
        self.assertEqual(codes(result), ["UNRESOLVED_REF", "UNRESOLVED_REF"])
        self.assertEqual(run(dict(CHAIN, modeRef={"status": "unknown"}))["findings"], [])

    def test_anchor_component_instance_resolved(self):
        inst = {"I1": dict(parentRef=None, pathSegments=["top"])}
        ok = model_loader.check_dft_records([MEM], "P1", "SNAP1", anchor_ids={"ANC-1"},
                                            component_ids={"CMP-TOP"}, instances=inst)
        self.assertEqual(ok["findings"], [])

    def test_anchor_component_instance_unresolved(self):
        inst = {"I1": dict(parentRef=None, pathSegments=["other"])}
        result = model_loader.check_dft_records([MEM], "P1", "SNAP1", anchor_ids={"ANC-9"},
                                                component_ids={"CMP-X"}, instances=inst)
        self.assertEqual(codes(result), ["UNRESOLVED_ANCHOR", "UNRESOLVED_COMPONENT", "UNRESOLVED_INSTANCE"])

    def test_instance_parent_cycle_rejected(self):
        inst = {"A": dict(parentRef="B", pathSegments=["top"]), "B": dict(parentRef="A", pathSegments=["x"])}
        result = model_loader.check_dft_records([MEM], "P1", "SNAP1", instances=inst)
        self.assertEqual(codes(result), ["INSTANCE_CYCLE", "INSTANCE_CYCLE", "UNRESOLVED_INSTANCE"])

    def test_unchecked_when_sources_not_given(self):
        self.assertEqual(run(MEM)["findings"], [])

    def test_duplicate_id(self):
        self.assertEqual(codes(run(MEM, MEM)), ["DUPLICATE_ID"])


if __name__ == "__main__":
    unittest.main()
