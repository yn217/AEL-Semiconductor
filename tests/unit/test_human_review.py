from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import human_review as hr


def ob(i='O1', **kw):
    base = dict(id=i, target_id='F1', target_revision='R1', review_kind='REV-H011', scope='ip', policy_revision='RP-1',
                required_roles=('DOMAIN_OWNER',), required_evidence=('quote',), evidence_present=('quote',),
                severity='P2', author='alice')
    return hr.make_obligation(**dict(base, **kw))


def approve(o, actor='bob', key='k1'):
    return hr.apply_decision(o, dict(decision='APPROVE', actor=actor, reason='ok'), actor_roles=('DOMAIN_OWNER',),
                             idempotency_key=key, expected_version=o.version)


def reopen(o, key):
    return hr.apply_decision(o, dict(decision='REOPEN', actor='bob', reason='r'), actor_roles=('DOMAIN_OWNER',),
                             idempotency_key=key, expected_version=o.version)


class HumanReviewTest(unittest.TestCase):
    def test_kinds_and_expected_set(self):
        self.assertEqual(len(hr.KINDS), 20)
        with self.assertRaises(hr.ReviewError):
            ob(review_kind='REV-H021')
        self.assertEqual(hr.expected_set(['O1', 'O2'], [ob('O1'), ob('O9')]), {'missing': ['O2'], 'unexpected': ['O9']})

    def test_queue_keeps_all_and_unevaluated_first(self):
        q = hr.queue([ob('A', severity='P3'), ob('B', severity=None), ob('C', severity='P0')])
        self.assertEqual([e['id'] for e in q], ['B', 'C', 'A'])
        self.assertIn('not evaluated', q[0]['reason'])

    def test_approve_rules(self):
        o, applied = approve(ob())
        self.assertEqual((o.state, applied, o.version), ('APPROVED', True, 1))
        with self.assertRaises(hr.ReviewError):
            approve(ob(), actor='alice')
        with self.assertRaises(hr.ReviewError):
            approve(ob(), actor='AI')
        with self.assertRaises(hr.ReviewError):
            approve(ob(evidence_present=()))
        with self.assertRaises(hr.ReviewError):
            hr.apply_decision(ob(), dict(decision='APPROVE', actor='bob'), actor_roles=('VIEWER',),
                              idempotency_key='x', expected_version=0)

    def test_conflict_and_idempotency(self):
        o, _ = approve(ob())
        again, applied = approve(o, key='k1')
        self.assertEqual((again, applied), (o, False))
        with self.assertRaises(hr.VersionConflict):
            hr.apply_decision(o, dict(decision='REJECT', actor='bob', reason='changed'),
                              actor_roles=('DOMAIN_OWNER',), idempotency_key='k1', expected_version=o.version)
        with self.assertRaises(hr.VersionConflict):
            hr.apply_decision(o, dict(decision='REJECT', actor='bob', reason='r'), actor_roles=('DOMAIN_OWNER',),
                              idempotency_key='k2', expected_version=0)

    def test_decision_requirements(self):
        o = ob()
        for d in (dict(decision='REJECT'), dict(decision='DEFER', reason='r'),
                  dict(decision='PROPOSE_WAIVER', reason='r', due='d', impact='i', gate_policy='g')):
            with self.assertRaises(hr.ReviewError):
                hr.apply_decision(o, dict(d, actor='bob'), actor_roles=('DOMAIN_OWNER',), idempotency_key='k', expected_version=0)
        deferred, _ = hr.apply_decision(o, dict(decision='DEFER', actor='bob', reason='r', due='2027-01-01', owner='c'),
                                        actor_roles=('DOMAIN_OWNER',), idempotency_key='k', expected_version=0)
        self.assertEqual(deferred.state, 'DEFERRED')
        waiver, _ = hr.apply_decision(o, dict(decision='PROPOSE_WAIVER', actor='bob', reason='r', due='d', impact='i', gate_policy='g'),
                                      actor_roles=('WAIVER_PROPOSER',), idempotency_key='w', expected_version=0)
        self.assertNotEqual(waiver.state, 'APPROVED')

    def test_two_approvers(self):
        o = ob(expected_decisions=2)
        o, _ = approve(o, 'bob', 'a')
        self.assertEqual(o.state, 'DECISION_PROPOSED')
        o, _ = approve(o, 'bob', 'b')
        self.assertEqual(o.state, 'DECISION_PROPOSED')
        o, _ = approve(o, 'carol', 'c')
        self.assertEqual(o.state, 'APPROVED')

    def test_rejection_resets_partial_approval(self):
        o, _ = approve(ob(expected_decisions=2), 'bob', 'a')
        o, _ = hr.apply_decision(o, dict(decision='REJECT', actor='carol', reason='incorrect'),
                                 actor_roles=('DOMAIN_OWNER',), idempotency_key='r', expected_version=o.version)
        o, _ = approve(o, 'dave', 'b')
        self.assertEqual(o.state, 'DECISION_PROPOSED')
        o, _ = approve(o, 'erin', 'c')
        self.assertEqual(o.state, 'APPROVED')
        with self.assertRaises(hr.ReviewError):
            hr.apply_decision(o, dict(decision='REJECT', actor='carol', reason='incorrect'),
                              actor_roles=('DOMAIN_OWNER',), idempotency_key='r2', expected_version=o.version)

    def test_persisted_replay_does_not_restore_revoked_approvals(self):
        from sael.review.human_review_store import replay
        base = ob(expected_decisions=2)
        current, _ = approve(base, 'bob', 'a')
        current, _ = hr.apply_decision(current, dict(decision='REJECT', actor='carol', reason='incorrect'),
            actor_roles=('DOMAIN_OWNER',), idempotency_key='r', expected_version=current.version)
        current, _ = approve(current, 'dave', 'b')
        rows = [(i + 1, json.dumps(dict(key=r['key'], record=r,
                state='REJECTED' if r['decision'] == 'REJECT' else 'DECISION_PROPOSED')))
                for i, r in enumerate(current.decisions)]
        restored = replay(base, rows)
        self.assertEqual(restored.decisions, current.decisions)
        restored, _ = approve(restored, 'erin', 'c')
        self.assertEqual(restored.state, 'APPROVED')

    def test_stale_and_reopen_keep_history(self):
        o, _ = approve(ob())
        s = hr.mark_revision(o, 'R2')
        self.assertTrue(s.stale)
        self.assertEqual(s.superseded[0], o.decisions)
        with self.assertRaises(hr.ReviewError):
            approve(s, key='n')
        r, _ = reopen(s, 'ro')
        self.assertEqual((r.state, r.stale), ('REOPENED', False))
        r3, _ = reopen(o, 'ro2')
        self.assertTrue(r3.decisions[0].get('revoked'))
        with self.assertRaises(hr.ReviewError):
            hr.close_with_commit_only(o)

    def items(self, n=3, **attrs):
        classification = dict.fromkeys(hr.GROUP_KEY)
        classification.update(reviewKind='REV-H011', condition='reset', scope='ip', targetRevision='R1', policyRevision='RP-1')
        classification.update(attrs)
        return [dict(obligation=ob('O%d' % i), attrs=dict(classification)) for i in range(n)]

    def test_bulk_flow(self):
        items = self.items()
        self.assertEqual(len(hr.group_candidates(items)), 1)
        diff = items + [dict(obligation=ob('O9'), attrs=dict(reviewKind='REV-H011', condition='reset', clockDomain='b'))]
        self.assertEqual(len(hr.group_candidates(diff)), 2)
        p = hr.bulk_preview(items)
        self.assertEqual(p.ids, ('O0', 'O1', 'O2'))
        d = dict(decision='APPROVE', actor='bob', reason='same')
        with self.assertRaises(hr.ReviewError):
            hr.bulk_commit(p, items, d, actor_roles=('DOMAIN_OWNER',), idempotency_key='b', confirmed=False)
        res = hr.bulk_commit(p, items, d, actor_roles=('DOMAIN_OWNER',), idempotency_key='b', confirmed=True)
        self.assertTrue(all(o.state == 'APPROVED' and o.decisions[0]['bulkDigest'] == p.digest for o in res.values()))
        changed = items + [dict(obligation=ob('O7'), attrs={})]
        with self.assertRaises(hr.ReviewError):
            hr.bulk_commit(p, changed, d, actor_roles=('DOMAIN_OWNER',), idempotency_key='b', confirmed=True)

    def test_bulk_exclusions_and_atomic_failure(self):
        items = [dict(obligation=ob('A', severity='P0'), attrs={}), dict(obligation=ob('B', severity=None), attrs={}),
                 dict(obligation=ob('C'), attrs={'conflict': True}), dict(obligation=ob('D', evidence_present=()), attrs={}),
                 dict(obligation=ob('E'), attrs={})]
        p = hr.bulk_preview(items)
        self.assertEqual(p.ids, ())
        self.assertEqual(set(p.excluded), {'A', 'B', 'C', 'D', 'E'})
        items[4] = dict(obligation=ob('E', author='bob'), attrs=self.items(1)[0]['attrs'])
        p2 = hr.bulk_preview(items)
        with self.assertRaises(hr.ReviewError):
            hr.bulk_commit(p2, items, dict(decision='APPROVE', actor='bob'), actor_roles=('DOMAIN_OWNER',),
                           idempotency_key='b', confirmed=True)

    def test_bulk_rejects_different_conditions_and_changed_evidence(self):
        items = self.items()
        preview = hr.bulk_preview(items)
        items[1]['attrs']['clockDomain'] = 'other'
        with self.assertRaises(hr.ReviewError):
            hr.bulk_preview(items)
        items[1]['attrs']['clockDomain'] = None
        items[1]['attrs']['override'] = 'new evidence'
        with self.assertRaises(hr.ReviewError):
            hr.bulk_commit(preview, items, dict(decision='APPROVE', actor='bob'), actor_roles=('DOMAIN_OWNER',),
                           idempotency_key='b', confirmed=True)

    def test_summary_separates_sources(self):
        a, _ = approve(ob('A'))
        s = hr.summarize([a, ob('B'), ob('C'), ob('D')], auto_verified=['B', 'A'], sampled=['C'])
        self.assertEqual((s['total'], s['humanApproved'], s['autoVerified'], s['unreviewed'], s['sampledChecked']), (4, 1, 1, 2, 1))
        self.assertEqual(s['approvalRate'], 0.25)


if __name__ == '__main__':
    unittest.main()
