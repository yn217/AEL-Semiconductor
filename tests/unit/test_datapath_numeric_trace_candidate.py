from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sael.core.datapath_numeric_trace_candidate import numeric_trace_view


class NumericTraceCandidateTest(unittest.TestCase):
    def setUp(self):
        scope = dict(snapshotId="S", profileId="P")
        self.formats = [dict(scope, id="F", width=128, signed=True)]
        self.operations = [dict(scope, id="O", operandRefs=["F"], resultRef="F",
                                referenceModelRef="M", mathDefinition="a+b")]
        self.stages = [dict(scope, id="ST", inputRefs=["F"], outputRefs=["F"])]
        self.trace = dict(scope, id="T", operationRef="O", width=128, signed=True, fractionBits=4,
                          values=dict(input=dict(kind="input", sourceRef="I", value=2**100),
                                      intermediate=dict(kind="reference", sourceRef="M", value=-2),
                                      expected=dict(kind="spec", sourceRef="A", value=-2),
                                      actual=dict(kind="rtl", sourceRef="RUN:1", value=-3)))

    def view(self, traces):
        return numeric_trace_view("S", "P", self.formats, self.operations, self.stages, traces)

    def test_values_are_exact_and_separate(self):
        result = self.view([self.trace])
        row = result["traceRows"][0]
        self.assertEqual(row["input"], str(2**100))
        self.assertEqual((row["intermediate"], row["expected"], row["actual"]), ("-2", "-2", "-3"))
        self.assertEqual(row["sources"]["actual"]["sourceRef"], "RUN:1")
        self.assertEqual(result["stages"][0]["id"], "ST")

    def test_scope_provenance_and_width_boundaries(self):
        trace = dict(self.trace, profileId="other")
        result = self.view([trace])
        self.assertEqual((result["traceRows"], result["excludedTraces"]), ([], 1))
        values = dict(self.trace["values"], actual=dict(kind="reference", sourceRef="M", value=1),
                      expected=dict(kind="spec", sourceRef="A", value=2**127))
        row = self.view([dict(self.trace, values=values)])["traceRows"][0]
        self.assertIsNone(row["actual"])
        self.assertIsNone(row["expected"])
        self.assertIsNone(self.view([dict(self.trace, width=4097)])["traceRows"][0]["input"])

    def test_missing_profile_does_not_use_unversioned_records(self):
        result = numeric_trace_view("S", None, self.formats, self.operations, self.stages, [self.trace])
        self.assertEqual((result["status"], result["traceRows"]), ("unknown", []))


if __name__ == "__main__":
    unittest.main()
