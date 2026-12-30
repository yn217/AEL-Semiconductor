import tests  # checkout bootstrap
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from sael.core import product_integration as decision
from sael.core import product_release_decisions as service
from sael.core.release_gate import scope_digest


SCOPE = dict(stage='M2', baselineCommit='a' * 40, snapshotId='S', profileId='P', fixtureDigest='F')
READY = dict(decision='ready_for_review', blockers=[], evidenceDigest='evidence-1', scopeDigest=scope_digest(SCOPE))
TIME = '2026-12-22T00:00:00Z'


def review(scope=SCOPE, gate=READY, risks=None):
    record = dict(provenance='human_approval', reviewerType='human', reviewerId='reviewer', result='approved',
                  scopeDigest=scope_digest(scope), gateDigest=decision.gate_digest(gate))
    if risks is not None:
        record['riskRefs'] = risks
    return record


class DecisionHistoryTests(unittest.TestCase):
    def test_risk_change_invalidates_human_approval(self):
        risks = ['R1']
        history = decision.record_human_decision([], SCOPE, READY, 'approved', review(risks=risks), TIME, risks)
        before = copy.deepcopy(history)
        changed = decision.recompute(history, SCOPE, READY, TIME, ['R1', 'R2'])
        self.assertEqual(changed[:len(history)], before)
        self.assertEqual(decision.current(changed)['decision'], 'ready_for_review')
        with self.assertRaises(ValueError):
            decision.record_human_decision(changed, SCOPE, READY, 'approved', review(risks=risks), TIME)
        approved = decision.record_human_decision(changed, SCOPE, READY, 'approved',
                                                 review(risks=['R1', 'R2']), TIME)
        self.assertEqual(decision.current(approved)['decision'], 'approved')

    def test_evidence_and_profile_changes_append_core_decisions(self):
        history = decision.record_human_decision([], SCOPE, READY, 'approved', review(), TIME)
        for scope, gate in ((dict(SCOPE, profileId='P2'), READY), (SCOPE, dict(READY, evidenceDigest='evidence-2'))):
            changed = decision.recompute(history, scope, gate, TIME)
            self.assertEqual(changed[:len(history)], history)
            self.assertEqual(decision.current(changed)['decision'],
                             'ready_for_review' if scope == SCOPE else 'not_ready')
            with self.assertRaises(ValueError):
                decision.record_human_decision(changed, scope, gate, 'approved', review(), TIME)

    def test_invalid_history_and_malformed_gate_cannot_be_reused(self):
        core = decision.compute_decision(SCOPE, READY, TIME)
        for rows in ([dict(core, decision='approved', reviewerRefs=['reviewer'])],
                     [dict(core, riskRefs=None)], [dict(core, scopeDigest='bad')]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                decision.recompute(rows, SCOPE, READY, TIME)
        for blockers in ([None], [dict(code='X')], ['bad']):
            with self.subTest(blockers=blockers), self.assertRaises(ValueError):
                decision.compute_decision(SCOPE, dict(decision='not_ready', blockers=blockers), TIME)

    def test_core_never_approves_and_risks_are_retained(self):
        history = decision.recompute([], SCOPE, READY, TIME, ['R2', 'R1'])
        self.assertEqual(decision.current(history)['decision'], 'ready_for_review')
        self.assertEqual(decision.recompute(history, SCOPE, READY, TIME), history)
        with self.assertRaises(ValueError):
            decision.record_human_decision(history, SCOPE, READY, 'approved', review(), TIME)

    def test_explicit_human_action_persists_without_rewriting_history(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'release.json').write_text(json.dumps(dict(scope=SCOPE, gates=[], evidence=[])), encoding='utf8')
            model = SimpleNamespace(root=root, paths={})
            assessment = dict(decision=dict(scopeDigest=scope_digest(SCOPE)), gate=READY)
            with patch.object(service.workflow, 'assess', return_value=assessment):
                rows = service.record_review(model, 'release.json', 'history.jsonl', 'approved', review(), TIME)
                original = (root / 'history.jsonl').read_bytes()
                self.assertEqual([r['decision'] for r in rows], ['ready_for_review', 'approved'])
                with self.assertRaises(ValueError):
                    service.record_review(model, 'release.json', 'history.jsonl', 'approved', review(), TIME)
                self.assertEqual((root / 'history.jsonl').read_bytes(), original)

    def test_stale_action_never_writes_history(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'release.json').write_text(json.dumps(dict(scope=SCOPE, gates=[], evidence=[])), encoding='utf8')
            model = SimpleNamespace(root=root, paths={})
            assessment = dict(decision=dict(scopeDigest=scope_digest(SCOPE)), gate=dict(READY, evidenceDigest='new'))
            with patch.object(service.workflow, 'assess', return_value=assessment), self.assertRaises(ValueError):
                service.record_review(model, 'release.json', 'history.jsonl', 'approved', review(), TIME)
            self.assertFalse((root / 'history.jsonl').exists())
            self.assertFalse((root / 'history.jsonl.lock').exists())


if __name__ == '__main__':
    unittest.main()
