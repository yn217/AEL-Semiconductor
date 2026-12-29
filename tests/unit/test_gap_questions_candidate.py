import unittest

from sael.analysis.gap_questions_candidate import questions_from_findings


class GapQuestionsCandidateTest(unittest.TestCase):
    def test_unresolved_types_keep_evidence_without_expectations(self):
        classes = ("missing_candidate", "conflict_candidate", "ambiguous",
                   "incomplete_search", "defined_direct")
        findings = [
            dict(probeRef=str(i), classification=c, sourceAnchorRefs=["REQ-1"],
                 probe=dict(targetKey='T', caseRef='C', observableRef='O', phase='post'),
                 missingUnits=["REQ-2"], undecidedRules=["R3"],
                 alternativeInterpretations=["hold", "clear"], searchedVersion="v1")
            for i, c in enumerate(classes)
        ]
        result = questions_from_findings(findings)
        self.assertEqual([q["kind"] for q in result], ["missing", "conflict", "ambiguity", "scope"])
        self.assertTrue(all(q["expected"] is None and q["answer"] is None for q in result))
        result[0]["evidence"]["sourceAnchorRefs"].append("changed")
        self.assertEqual(findings[0]["sourceAnchorRefs"], ["REQ-1"])
        self.assertEqual(result[1]["evidence"]["alternativeInterpretations"], ["hold", "clear"])
        self.assertEqual(result[3]["evidence"]["missingUnits"], ["REQ-2"])
        unknown = questions_from_findings([dict(probeRef='x', classification='missing_candidate')])[0]
        self.assertEqual(unknown['kind'], 'target_unknown')
