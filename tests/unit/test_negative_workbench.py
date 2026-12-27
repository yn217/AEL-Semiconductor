import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import negative_workbench as nw
from run_ledger import RunLedger


class NegativeWorkbenchTest(unittest.TestCase):
    def test_independent_review_and_human_approval(self):
        candidate = dict(id='N', taskId='T', obligationId='K', occurrenceId='O', perspectiveId='P',
                         perspectiveRevision=1, disposition='NO_REQUIREMENT', inputDigest='I', passId='A')
        sources = {'O': dict(text='Write updates pointer', locatorRef='L', digest='D', version='R')}
        shard = dict(plan=dict(profileId='profile', scopeDigest='S', tasks=[
            dict(taskId='T', primary=[dict(occurrenceId='O')], supplementary=[])]),
            occurrenceRefs={'O': dict(requires=[])})
        ev = {'E': dict(occurrenceId='O', locatorRef='L', quote='Write updates pointer')}
        decision = dict(scope='LOCAL_OCCURRENCE', reasonCode='NO_LOCAL_NORMATIVE_STATEMENT',
            reason='No reset rule in this occurrence', evidenceRefs=['E'], searchedOccurrenceRefs=['O'],
            unresolvedReferenceRefs=[], applicabilityRuleRef=None)
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RunLedger(Path(tmp) / 'run.sqlite3')
            try:
                with patch('negative_workbench.context', return_value=({'N': candidate}, sources)):
                    def call(op, actor, payload):
                        return nw.action(tmp, shard, ledger, op, actor, 'review', payload)
                    def save(actor, command):
                        payload = dict(command=command)
                        preview = call('negative-preview', actor, payload)
                        return call('negative-save', actor, dict(payload, previewDigest=preview['previewDigest']))
                    incomplete = call('negative-preview', 'author', dict(command=dict(kind='propose', id='N',
                        evidence=ev, negativeDecision=dict(decision, reasonCode='SEARCH_INCOMPLETE'))))
                    self.assertEqual(incomplete['entries']['N']['state'], 'NEEDS_CONTEXT')
                    save('author', dict(kind='propose', id='N', evidence=ev, negativeDecision=decision))
                    with self.assertRaises(ValueError):
                        save('author', dict(kind='independent', id='N', observation=dict(found=False, evidence=ev)))
                    save('reviewer', dict(kind='independent', id='N', observation=dict(found=False, evidence=ev)))
                    final = save('human', dict(kind='decide', id='N', state='APPROVED'))
                    self.assertEqual(final['entries']['N']['state'], 'APPROVED')
            finally:
                ledger.close()
