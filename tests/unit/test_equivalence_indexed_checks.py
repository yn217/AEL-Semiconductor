import unittest
from sael.verification.verification_equivalence import classify, find_candidates


def signature(name, checks):
    return dict(id=name, profileId="p", scopeRef="fifo", semanticVersion="1",
                preconditionRefs=[], stimulusSequence=["read"], temporalRelations=[],
                resourceRelations=[], expectedChecks=checks, obligationRefs=["O"])


class IndexedChecks(unittest.TestCase):
    def test_typed_times_and_observations_are_comparable(self):
        a = signature("A", [dict(id="a", observationRef={"port": "data"}, time={"edge": 1}, expected=0)])
        b = signature("B", [dict(id="b", observationRef={"port": "data"}, time={"edge": 1}, expected=1)])
        self.assertEqual(classify(a, b)["classification"], "unknown")
        self.assertEqual(find_candidates(a, [b])["candidates"][0]["classification"], "unknown")

    def test_many_checks_preserve_original_ids_and_multiplicity(self):
        a = signature("A", [dict(id=f"a{i}", observationRef=f"p{i}", time=1, expected=0) for i in range(3000)])
        b = signature("B", [dict(id=f"b{i}", observationRef=f"p{i}", time=1, expected=0)
                             for i in reversed(range(3000))])
        result = classify(a, b)
        self.assertEqual(result["classification"], "equivalence_candidate")
        self.assertEqual(result["matchedCheckpointPairs"][0], ["a0", "b0"])


if __name__ == "__main__":
    unittest.main()
