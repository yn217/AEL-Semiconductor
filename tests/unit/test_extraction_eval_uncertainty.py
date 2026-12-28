import unittest

from extraction_eval import evaluate, gate
from unit.test_extraction_eval import G, M


class ExtractionEvalUncertaintyTest(unittest.TestCase):
    def test_ambiguous_match_cannot_pass_f1_gate(self):
        result = evaluate(G(2), [dict(id="E0")], [M("E0", ["G0"], state="AMBIGUOUS")])
        self.assertEqual(result["metrics"]["EVAL-003"]["state"], "UNRESOLVED")
        self.assertEqual(gate(result, min_f1=0)["minimum"], "UNDECIDED")
