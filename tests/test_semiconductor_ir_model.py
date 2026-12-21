import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from semiconductor_ir import IRStore, IRError


def syn(i="u1", **kw):
    n = {"id": i, "kind": "DesignUnit", "layer": "syntax", "snapshotId": "s1", "profileId": "p1",
         "origin": {"adapter": "x", "inputDigest": "d"}}
    n.update(kw)
    return n


def intent(i="u1"):
    return {"id": i, "kind": "DesignUnit", "layer": "intent"}


def ref(l, i):
    return {"layer": l, "id": i}


class T(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
