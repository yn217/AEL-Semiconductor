from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_spec_review import CLASSIFICATIONS, normalize_finding

CE = dict(precondition='full', action='write+read', timing='same cycle',
          expectedDifference='no update vs update', basis='spec#12')


def raw(**changes):
    return dict(dict(targetKey='U1|R1|p|c', ruleId='SR-01', classification='missing_candidate',
                     affectedRefs=['U1'], sourceAnchorRefs=['A1'], searchScope={'units': ['U1']},
                     missingUnits=[], rationale='why', alternativeInterpretations=[],
                     proposedDisposition='review'), **changes)


class FindingCandidateTest(unittest.TestCase):
    def run_one(self, **changes):
        return normalize_finding(raw(**changes), known_anchors={'A1'})

    def test_all_classifications_accepted(self):
        for name in CLASSIFICATIONS:
            extra = {'counterexample': CE} if name == 'conflict_candidate' else {}
            result = self.run_one(classification=name, **extra)
            self.assertTrue(result['ok'], name)
            self.assertEqual(result['finding']['classification'], name)
            self.assertIs(result['finding']['confirmed'], False)

    def test_missing_units_prefer_incomplete_search(self):
        for name in ('missing_candidate', 'no_finding_candidate', 'not_applicable_candidate'):
            finding = self.run_one(classification=name, missingUnits=['U9'])['finding']
            self.assertEqual(finding['classification'], 'incomplete_search')
            self.assertEqual(finding['requestedClassification'], name)

    def test_unknown_scope_not_asserted(self):
        finding = self.run_one(classification='no_finding_candidate', searchScope=None)['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')
        self.assertIsNone(finding['searchScope'])

    def test_conflict_needs_counterexample(self):
        self.assertEqual(self.run_one(classification='conflict_candidate')['finding']['classification'],
                         'ambiguous')

    def test_counterexample_fields_required(self):
        bad = dict(CE, timing=' ')
        result = self.run_one(classification='conflict_candidate', counterexample=bad)
        self.assertFalse(result['ok'])
        self.assertIn('counterexample.timing is required', result['errors'])

    def test_counterexample_preserved(self):
        finding = self.run_one(classification='conflict_candidate', counterexample=CE)['finding']
        self.assertEqual(finding['counterexample'], CE)

    def test_missing_without_anchor_not_asserted(self):
        finding = self.run_one(sourceAnchorRefs=[])['finding']
        self.assertEqual(finding['classification'], 'incomplete_search')

    def test_rejections(self):
        self.assertFalse(self.run_one(classification='bogus')['ok'])
        self.assertFalse(self.run_one(sourceAnchorRefs=['ghost'])['ok'])
        self.assertFalse(self.run_one(targetKey='')['ok'])
        self.assertFalse(self.run_one(missingUnits=None)['ok'])
        self.assertFalse(normalize_finding([])['ok'])

    def test_input_cannot_confirm(self):
        self.assertIs(self.run_one(confirmed=True)['finding']['confirmed'], False)


if __name__ == '__main__':
    unittest.main()
