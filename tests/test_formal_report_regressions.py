import unittest

from formal_report import gate, normalize_report


def result(**changes):
    entry = dict(taskRef='T', propertyRef='P', toolStatus='proven', provenance='tool',
                 vacuous=False, coverReached=True, assumptions=[dict(id='A', satisfiable=True)],
                 anchorRef='A-spec', codeRef='A-rtl', sourceText='Requirement')
    entry.update(changes)
    return normalize_report(dict(kind='formal', snapshotId='S', profileId='p', results=[entry]),
                            'S', 'p')['results'][0]


class FormalReportRegressions(unittest.TestCase):
    def test_unattributed_and_unbounded_claims_cannot_gate(self):
        self.assertEqual(gate(result(provenance='demo'), 'unbounded'), 'incomplete')
        self.assertEqual(gate(result(toolStatus='no_cex'), 'bounded'), 'incomplete')
        self.assertEqual(gate(result(propertyRef=None), 'unbounded'), 'incomplete')
        self.assertEqual(gate(result(), 'unbounded'), 'reviewable')

    def test_comparison_context_preserved_without_counterexample(self):
        r = result()
        self.assertEqual(r['assumptionRefs'], ['A'])
        self.assertEqual((r['anchorRef'], r['codeRef'], r['sourceText']),
                         ('A-spec', 'A-rtl', 'Requirement'))

    def test_invalid_empty_results_are_rejected(self):
        for invalid in ({}, '', None):
            with self.assertRaises(ValueError):
                normalize_report(dict(kind='formal', snapshotId='S', profileId='p', results=invalid), 'S', 'p')
