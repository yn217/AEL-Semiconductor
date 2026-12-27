import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import datapath_numeric as numeric


class NumericReferenceViewTests(unittest.TestCase):
    def test_reference_metadata_and_intermediate_formats_are_scoped(self):
        common = dict(snapshotId="S", profileId="P")
        formats = [dict(common, id="F", width=8), dict(common, id="I", width=18)]
        ops = [dict(common, id="OP", operandRefs=["F"], resultRef="F", intermediateFormats=["I"],
                    referenceModelRef="V")]
        vectors = [dict(common, id="V", modelVersion="v1", precision="int18"),
                   dict(snapshotId="OTHER", profileId="P", id="V", modelVersion="v2")]
        row = numeric.numeric_view("S", "P", formats, ops, [], vectors)["operations"][0]
        self.assertEqual(row["referenceModel"]["modelVersion"], "v1")
        self.assertEqual(row["intermediateDataTypes"]["I"]["width"], 18)
        row = numeric.numeric_view("S", "P", formats, ops, [], vectors[1:])["operations"][0]
        self.assertIsNone(row["referenceModel"])
