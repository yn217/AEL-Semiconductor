import hashlib
from importlib.util import find_spec
from pathlib import Path
import unittest

from sael.analysis.rtl_intent_target_projection import (
    candidate_from_syntax, target_from_ir, target_from_syntax)
from rtl_intent_extraction import check_candidate, check_target


def ir():
    return dict(snapshotId="S1", profileId="P1", nodes={
        "I": dict(id="I", kind="Instance", layer="elaborated", definitionRef="D"),
        "D": dict(id="D", kind="DesignUnit"),
        "P": dict(id="P", kind="Process", ownerRef="D"),
        "PORT": dict(id="PORT", kind="Port", layer="elaborated", ownerRef="D", name="data", typeRef="T"),
        "T": dict(id="T", kind="Type", layer="elaborated", widthState="known", width="8"),
    })


class ProjectionTest(unittest.TestCase):
    def test_elaborated_identity_and_shared_definition_width(self):
        data = ir()
        t = target_from_ir(data, "I", snapshot_id="S1", profile_id="P1", ir_ref="IR1", process_id="P")
        self.assertEqual(t["symbolRefs"], [dict(name="data", width=8, widthSource="elaborated")])
        self.assertTrue(all(v == "unknown" for v in t["coveredScope"].values()))
        data["nodes"]["I2"] = dict(kind="Instance", layer="elaborated", definitionRef="D")
        t = target_from_ir(data, "I2", snapshot_id="S1", profile_id="P1", ir_ref="IR1")
        self.assertEqual(t["symbolRefs"][0]["widthSource"], "unknown")
        self.assertIsNone(t["symbolRefs"][0]["width"])
        with self.assertRaises(ValueError):
            target_from_ir(data, "I", snapshot_id="S2", profile_id="P1", ir_ref="IR1")
        with self.assertRaises(ValueError):
            target_from_ir(data, "I", snapshot_id="S1", profile_id="P2", ir_ref="IR1")
        with self.assertRaises(ValueError):
            target_from_ir(data, "I", snapshot_id="S1", profile_id="P1", ir_ref="IR1", process_id="missing")

    def test_syntax_projection_keeps_gaps_and_byte_evidence(self):
        raw = dict(snapshotId="S1", profileId="P1", coveredScope=dict(
            uncovered=[dict(kind="unexpanded_generate")]))
        candidate = dict(id="rtl:module:1", role="state_update", readRefs=["req"], writeRefs=["q"],
                         effectRefs=[], guardRefs=[dict(id="g0")],
                         timing=dict(kind="sequential", assignment="blocking_in_sequential"),
                         sourceSpans=[dict(startByte=3, endByte=6)], limitations=[])
        t = target_from_syntax(raw, [candidate])
        self.assertIsNone(t["instanceRef"])
        self.assertEqual(t["coveredScope"]["unexpandedGenerate"], "present")
        self.assertTrue(all(s["width"] is None for s in t["symbolRefs"]))
        c = candidate_from_syntax(candidate, t, artifact_id="RTL", source_text="abcxyz")
        self.assertEqual(c["timing"], "unknown")
        self.assertEqual(c["sourceSpans"][0]["contentDigest"], hashlib.sha256(b"xyz").hexdigest())
        self.assertEqual(check_candidate(c, t), [])
        self.assertEqual(check_target(t), [])
        self.assertEqual(c["matchedRequirementRefs"], [])
        with self.assertRaises(ValueError):
            candidate_from_syntax(candidate, t, artifact_id="RTL", source_text="short")

    def test_nba_only_when_explicit(self):
        target = target_from_syntax(dict(snapshotId="S", profileId="P", coveredScope={}), [])
        candidate = dict(id="c", timing=dict(kind="sequential", assignment="nba"),
                         sourceSpans=[dict(startByte=0, endByte=1)])
        self.assertEqual(candidate_from_syntax(candidate, target, artifact_id="RTL", source_text="x")["timing"],
                         "sequential_nba")

    @unittest.skipUnless(find_spec("pyslang"), "pyslang is required for syntax evidence")
    def test_fifo_parser_evidence_projects_to_contract(self):
        from rtl_intent_extraction import extract
        root = Path(__file__).resolve().parents[2]
        source = (root / "examples/sync_fifo/rtl/sync_fifo.sv").read_text(encoding="utf-8")
        parsed = extract(source, snapshot_id="S1", profile_id="P1")
        target = target_from_syntax(parsed["targets"][0], parsed["candidates"])
        projected = [candidate_from_syntax(c, target, artifact_id="RTL", source_text=source)
                     for c in parsed["candidates"]]
        self.assertTrue(projected)
        self.assertTrue(all(c["origin"] == "rtl_observation" and not c["matchedRequirementRefs"]
                            for c in projected))
