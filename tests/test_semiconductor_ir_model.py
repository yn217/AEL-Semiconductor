import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from semiconductor_ir import IRStore, IRError, validate_record, validate_records


def syn(i="u1", **kw):
    n = {"id": i, "kind": "DesignUnit", "layer": "syntax", "snapshotId": "s1", "profileId": "p1",
         "origin": {"adapter": "x", "inputDigest": "d"}}
    n.update(kw)
    return n


def intent(i="u1"):
    return {"id": i, "kind": "DesignUnit", "layer": "intent"}


def ref(l, i):
    return {"layer": l, "id": i}


class StoreTest(unittest.TestCase):
    def test_same_id_across_layers_coexist(self):
        s = IRStore()
        s.add(intent()); s.add(syn())
        self.assertEqual(set(s.same_id("u1")), {"intent", "syntax"})

    def test_overwrite_rejected(self):
        s = IRStore(); s.add(syn())
        with self.assertRaises(IRError): s.add(syn())

    def test_analysis_requires_snapshot_profile_origin(self):
        for k in ("snapshotId", "profileId", "origin"):
            n = syn(); del n[k]
            with self.assertRaises(IRError): IRStore().add(n)

    def test_bad_layer_and_quality(self):
        with self.assertRaises(IRError): IRStore().add(syn(layer="x"))
        with self.assertRaises(IRError): IRStore().add(syn(quality="ok"))

    def test_degraded_quality_needs_diagnostic(self):
        with self.assertRaises(IRError): IRStore().add(syn(quality="partial"))
        IRStore().add(syn(quality="partial", diagnosticRefs=["d1"]))

    def test_no_approval_flag_on_parser_output(self):
        with self.assertRaises(IRError): IRStore().add(syn(approved=True))

    def _two(self):
        s = IRStore(); s.add(intent()); s.add(syn("a")); return s

    def test_mapping_defaults_unknown(self):
        s = self._two()
        s.add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"), "basis": "structural"})
        self.assertEqual(s.mappings_for("syntax", "a")[0]["functionalMatch"], "unknown")

    def test_structural_match_not_functional(self):
        s = self._two()
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"),
                           "basis": "structural", "functionalMatch": "match"})

    def test_mapping_errors(self):
        s = self._two(); s.add(syn("b", snapshotId="s2")); s.add(syn("c", kind="Port", layer="elaborated"))
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m1", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "zz"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m2", "fromRef": ref("elaborated", "c"), "toRef": ref("syntax", "b"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m3", "fromRef": ref("syntax", "a"), "toRef": ref("syntax", "b"), "basis": "name"})
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m4", "fromRef": ref("intent", "u1"), "toRef": ref("syntax", "a"), "basis": "trace"})

    def test_profile_mismatch(self):
        s = IRStore(); s.add(syn("a")); s.add(syn("e", layer="elaborated", profileId="p2"))
        with self.assertRaises(IRError):
            s.add_mapping({"id": "m", "fromRef": ref("syntax", "a"), "toRef": ref("elaborated", "e"), "basis": "name"})

    def test_schema_parses_and_not_in_record_schema(self):
        root = Path(__file__).resolve().parents[1]
        json.loads((root / "schemas/semiconductor-ir-candidate.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("semiconductor-ir", (root / "schemas/record.schema.json").read_text(encoding="utf-8"))


GOOD = {
    "id": "n1", "kind": "Port", "layer": "syntax", "snapshotId": "s1", "profileId": "p1",
    "origin": {"adapter": "sv", "version": "1", "inputDigest": "a" * 64,
               "sourceSpans": [{"artifactId": "A1", "start": 0, "end": 4}]},
    "quality": "complete", "diagnosticRefs": [],
}


def rules(record):
    return {rule for rule, _ in validate_record(record)}


def variant(**changes):
    record = copy.deepcopy(GOOD)
    record.update(changes)
    return record


class CommonRecordTest(unittest.TestCase):
    def test_valid_record(self):
        self.assertEqual(validate_record(GOOD), [])

    def test_all_kinds_layers_qualities(self):
        for kind in ("DesignUnit", "Dependency", "Resource"):
            self.assertEqual(validate_record(variant(kind=kind)), [])
        for layer in ("intent", "elaborated", "evidence"):
            self.assertEqual(validate_record(variant(layer=layer)), [])
        for quality in ("partial", "unsupported", "unresolved"):
            self.assertEqual(validate_record(variant(quality=quality, diagnosticRefs=["d1"])), [])

    def test_form_errors(self):
        self.assertEqual(rules(variant(kind="Widget")), {"IR-FORM"})
        self.assertEqual(rules(variant(layer="unknown")), {"IR-FORM"})
        self.assertEqual(rules(variant(quality="ok")), {"IR-FORM"})
        self.assertEqual(rules(variant(id="")), {"IR-FORM"})
        self.assertEqual(rules(variant(diagnosticRefs=["d", "d"])), {"IR-FORM"})
        self.assertEqual(rules(variant(origin={**GOOD["origin"], "inputDigest": "ABC"})), {"IR-FORM"})
        self.assertEqual(rules("x"), {"IR-FORM"})
        missing = copy.deepcopy(GOOD)
        del missing["origin"]
        self.assertEqual(rules(missing), {"IR-FORM"})

    def test_analysis_results_need_snapshot_and_profile(self):
        for layer in ("syntax", "elaborated"):
            for field in ("snapshotId", "profileId"):
                record = variant(layer=layer)
                del record[field]
                self.assertEqual(rules(record), {"IR-SNAPSHOT"})

    def test_no_approval_flag(self):
        self.assertEqual(rules(variant(approved=True)), {"IR-APPROVAL"})
        self.assertEqual(rules(variant(layer="intent", lifecycle="approved")), {"IR-APPROVAL"})

    def test_spans_and_generated_nodes(self):
        bad = variant(origin={**GOOD["origin"], "sourceSpans": [{"artifactId": "A", "start": 4, "end": 4}]})
        self.assertEqual(rules(bad), {"IR-SPAN"})
        bare = variant(origin={**GOOD["origin"], "sourceSpans": []})
        self.assertEqual(rules(bare), {"IR-SPAN"})
        bare["origin"]["generatedReason"] = "implicit net"
        self.assertEqual(validate_record(bare), [])

    def test_degraded_quality_needs_diagnostics(self):
        self.assertEqual(rules(variant(quality="partial")), {"IR-QUALITY"})

    def test_set_checks(self):
        diagnostics = {"d1": ("s1", "p1"), "dz": ("s2", "p1")}
        a = variant(quality="partial", diagnosticRefs=["d1"])
        self.assertEqual(validate_records([a], diagnostics), [])
        found = {r for r, _ in validate_records([a, copy.deepcopy(a)], diagnostics)}
        self.assertEqual(found, {"IR-ID"})
        other_layer = variant(layer="elaborated", quality="partial", diagnosticRefs=["d1"])
        self.assertEqual(validate_records([a, other_layer], diagnostics), [])
        cross = variant(quality="partial", diagnosticRefs=["dz"])
        self.assertEqual({r for r, _ in validate_records([cross], diagnostics)}, {"IR-XVERSION"})
        missing = variant(quality="partial", diagnosticRefs=["nope"])
        self.assertEqual({r for r, _ in validate_records([missing], diagnostics)}, {"IR-XVERSION"})


if __name__ == "__main__":
    unittest.main()
