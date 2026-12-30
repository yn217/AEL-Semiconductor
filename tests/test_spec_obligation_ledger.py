"""Focused fixed-scope and obligation-ledger regressions for docs/83."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
from sael.analysis.spec_completeness import evaluate, gate_dimension_rates
from sael.analysis.spec_completeness_targets import evaluate_targets, scope_digest
from sael.analysis.spec_obligation_ledger import reconcile_obligations

SCOPE = dict(id='S', snapshotId='SN', profileId='P', catalogDigest='C',
             partitionDigest='D', ruleSetDigest='R', bounds=dict(dimensions=['source']),
             approvalState='approved')
KEY = dict(requirementId='REQ', acceptanceId='AC', profileId='P', viewpointId='FUNC',
           partitionId='PART', caseId=None, expectationId=None, ruleVersion='1')


class ObligationLedgerTests(unittest.TestCase):
    def setUp(self):
        self.digest = scope_digest(SCOPE)
        self.evidence = {
            'source': dict(kind='source', scopeDigest=self.digest, contentDigest='D', origin='spec', fetched=True),
            'E': dict(kind='evaluation', scopeDigest=self.digest, targetKey='A', sourceRefs=['source']),
            'R': dict(kind='review', scopeDigest=self.digest, targetKey='A', reviewerId='H', subjectRef='E'),
        }
        self.proposal = dict(scopeDigest=self.digest, targetKey=KEY, sourceAnchorRefs=['A'],
                             expectedBehavior='Hold the value')
        self.units = {'A': dict(scopeDigest=self.digest, origin='spec', fetched=True)}
        self.obligation = dict(id='OB1', scopeDigest=self.digest, targetKey=KEY, lifecycle='approved')

    def test_unique_match_and_unresolved_evidence(self):
        rows = reconcile_obligations(SCOPE, [self.proposal] * 2, [self.obligation], self.units)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['state'], rows[0]['matchingObligationRefs']), ('linked', ['OB1']))
        bad = {'A': dict(self.units['A'], origin='rtl')}
        row = reconcile_obligations(SCOPE, [self.proposal], [self.obligation], bad)[0]
        self.assertEqual((row['state'], row['unresolvedAnchorRefs']), ('needs_input', ['A']))
        row = reconcile_obligations(SCOPE, [dict(self.proposal, expectedBehavior=None)], [], self.units)[0]
        self.assertEqual(row['state'], 'needs_input')

    def test_ambiguous_and_old_obligations_never_auto_link(self):
        second = dict(self.obligation, id='OB2')
        row = reconcile_obligations(SCOPE, [self.proposal], [self.obligation, second], self.units)[0]
        self.assertEqual(row['state'], 'ambiguous')
        old = dict(self.obligation, scopeDigest='old')
        row = reconcile_obligations(SCOPE, [self.proposal], [old], self.units)[0]
        self.assertEqual(row['state'], 'proposed')
        with self.assertRaises(ValueError):
            reconcile_obligations(SCOPE, [dict(self.proposal, scopeDigest='old')], [], self.units)
        with self.assertRaises(ValueError):
            reconcile_obligations(SCOPE, [self.proposal, dict(self.proposal, expectedBehavior='Other')], [], self.units)
        with self.assertRaises(ValueError):
            reconcile_obligations(SCOPE, [dict(self.proposal, targetKey=dict(KEY, profileId='other'))], [], self.units)

    def test_gate_rejects_impossible_counts_and_unapproved_scope(self):
        counts = dict(expectedCount='2', enumeratedCount='1', evaluatedCount='2',
                      reviewedCount='1', excludedCount='0', excludedApprovedCount='0')
        with self.assertRaises(ValueError):
            gate_dimension_rates(counts)
        counts.update(enumeratedCount='2', evaluatedCount='1', reviewedCount='2')
        with self.assertRaises(ValueError):
            gate_dimension_rates(counts)
        counts.update(evaluatedCount='2', reviewedCount='2', unknownCount='0', blockedCount='0', failedCount='0')
        gate = dict(scopeFixed=True, cursorExhausted=True, missingMaterials=0, undecidedApplicability=0)
        self.assertTrue(evaluate(SCOPE, dict(source=counts), gate)['complete'])
        self.assertFalse(evaluate(dict(SCOPE, approvalState='draft'), dict(source=counts), gate)['complete'])

    def test_pending_exclusion_stays_in_denominator_and_blocks_gate(self):
        human = dict(state='approved', reviewerKind='human', reviewerId='H', evidenceRef='R')
        targets = [dict(targetKey='A', scopeDigest=self.digest, state='evaluated', applicability='applicable',
                        evidenceRef='E', review=human)]
        exclusions = [dict(targetKey='A', scopeDigest=self.digest, decision=dict(human, reviewerKind='ai'))]
        result = evaluate_targets(SCOPE, dict(source=dict(plannedKeys=['A'], targets=targets, exclusions=exclusions)),
                                  cursor_exhausted=True, missing_materials=0, evidence=self.evidence)
        self.assertEqual(result['dimensions']['source']['evaluation']['denominator'], '1')
        self.assertEqual(result['ledger']['source']['pendingExclusions'], ['A'])
        self.assertFalse(result['complete'])

    def test_self_review_and_blank_evidence_do_not_complete(self):
        human = dict(state='approved', reviewerKind='human', reviewerId='H', evidenceRef='R')
        target = dict(targetKey='A', scopeDigest=self.digest, state='evaluated', applicability='applicable',
                      evidenceRef='E', evaluatorKind='human', evaluatorId='H', review=human)
        def evaluate_target(row):
            return evaluate_targets(SCOPE, dict(source=dict(plannedKeys=['A'], targets=[row])),
                                    cursor_exhausted=True, missing_materials=0, evidence=self.evidence)
        self.assertFalse(evaluate_target(target)['complete'])
        self.assertTrue(evaluate_target(dict(target, evaluatorId='OTHER'))['complete'])
        self.assertFalse(evaluate_target(dict(target, evaluatorId='OTHER', evidenceRef='  '))['complete'])


if __name__ == '__main__':
    unittest.main()
