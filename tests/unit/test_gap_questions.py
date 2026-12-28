import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from gap_questions import classify

PROBE = {'targetKey': 'T', 'caseRef': 'C', 'observableRef': 'O', 'phase': 'post'}


def rule(rid, expected, origin='direct', **kw):
    return dict({'id': rid, 'origin': origin, 'approved': True, 'applicable': True, 'phase': 'post',
                 'expected': expected, 'sourceRefs': ['S-' + rid]}, **kw)


class GapQuestionsTest(unittest.TestCase):
    def test_unbacked_expectations_and_typed_values_never_resolve(self):
        missing = classify(PROBE, [rule('A', 1, sourceRefs=[])], search_complete=True)
        self.assertEqual(missing['classification'], 'incomplete_search')
        self.assertIn('A', missing['evidence']['missingUnits'])
        self.assertIsNone(missing['expected'])
        unknown = classify(PROBE, [rule('A', None)], search_complete=True)
        self.assertEqual(unknown['classification'], 'incomplete_search')
        for first, second in ((True, 1), ({'value': False}, {'value': 0})):
            conflict = classify(PROBE, [rule('A', first), rule('B', second)], search_complete=True)
            self.assertEqual(conflict['classification'], 'conflict_candidate')
            self.assertIsNone(conflict['expected'])

    def test_contract_vectors(self):
        path = ROOT / 'tests/contracts/implicit-specification-gap-vectors.json'
        vectors = json.loads(path.read_text('utf-8'))['vectors']
        for v in vectors:
            origin = 'general' if v['mode'] == 'general' else 'direct'
            rules = [rule('R%d' % i, e, origin) for i, e in enumerate(v['expectations'])]
            f = classify(PROBE, rules, search_complete=v['complete'])
            self.assertEqual(f['classification'], v['expected'], v['id'])

    def test_open_question_withholds_expectation_and_carries_evidence(self):
        f = classify(PROBE, [rule('A', 1), rule('B', 0)], search_complete=True)
        self.assertEqual(f['classification'], 'conflict_candidate')
        self.assertIsNone(f['expected'])
        self.assertEqual(f['question']['kind'], 'conflicting_rules')
        self.assertEqual(f['evidence']['sourceRefs'], ['S-A', 'S-B'])
        self.assertEqual(f['evidence']['witness']['ruleIds'], ['A', 'B'])
        self.assertEqual(f['review'], 'candidate')

    def test_missing_and_incomplete(self):
        f = classify(PROBE, [], search_complete=False, missing_units=['doc2'])
        self.assertEqual((f['classification'], f['question']['kind']), ('incomplete_search', 'missing_material'))
        self.assertEqual(f['evidence']['missingUnits'], ['doc2'])
        f = classify(PROBE, [rule('A', 1, applicable=None)], search_complete=True)
        self.assertEqual(f['classification'], 'incomplete_search')

    def test_unknown_target(self):
        f = classify(dict(PROBE, targetKey=''), [rule('A', 1)], search_complete=True)
        self.assertEqual(f['question']['kind'], 'target_unknown')
        self.assertIsNone(f['expected'])

    def test_ambiguous_interpretations(self):
        alts = [{'id': 'A', 'expected': 1}, {'id': 'B', 'expected': 2}]
        f = classify(PROBE, [], search_complete=True, interpretations=alts)
        self.assertEqual(f['classification'], 'ambiguous')
        self.assertEqual(len(f['evidence']['alternativeInterpretations']), 2)

    def test_rtl_test_ai_and_unapproved_not_basis(self):
        rules = [rule('R', 1, 'rtl'), rule('T', 1, 'test'), rule('I', 1, 'ai'), rule('U', 1, approved=False)]
        f = classify(PROBE, rules, search_complete=True)
        self.assertEqual(f['classification'], 'missing_candidate')
        self.assertEqual(f['evidence']['ignoredBasis'], ['R', 'T', 'I', 'U'])

    def test_explicit_priority_and_phase_mismatch(self):
        f = classify(PROBE, [rule('A', 1), rule('B', 0, explicitPriority='A')], search_complete=True)
        self.assertEqual((f['classification'], f['expected']), ('defined_direct', 0))
        with self.assertRaises(ValueError):
            classify(PROBE, [rule('A', 1, phase='pre')], search_complete=True)

    def test_inapplicable_rule_ignored(self):
        f = classify(PROBE, [rule('A', 1), rule('B', 0, applicable=False)], search_complete=True)
        self.assertEqual(f['classification'], 'defined_direct')

    def test_unverified_and_cyclic_priorities_withhold_expectation(self):
        f = classify(PROBE, [rule('A', 1, approved='false')], search_complete=True)
        self.assertIsNone(f['expected'])
        f = classify(PROBE, [rule('A', 1, explicitPriority='B'),
                             rule('B', 0, explicitPriority='A')], search_complete=True)
        self.assertEqual(f['classification'], 'conflict_candidate')
        self.assertIsNone(f['expected'])
        f = classify(PROBE, [rule('A', 1)], search_complete=True,
                     interpretations=[{'id': 'B', 'expected': 0}])
        self.assertEqual(f['classification'], 'ambiguous')


if __name__ == '__main__':
    unittest.main()
