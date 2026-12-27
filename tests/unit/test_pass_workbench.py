import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai_task_planner as planner
import pass_workbench as pw
from run_ledger import RunLedger


class PassWorkbenchTest(unittest.TestCase):
    def test_policy_binds_actual_obligation_set(self):
        import planner_workbench as wb
        from extraction_perspectives import common_library
        from ip_perspective_packs import load_packs
        scope = dict(coverageScopeId='C', projectId='P', snapshotId='S', profileId='F', generation=1,
            decompositionDigest='D', entries=[dict(occurrenceId='O', processingRole='PRIMARY')])
        metadata = {'O': dict(occurrenceId='O', order=0, groupId='G', tokens=20, status='available', digest='H')}
        meta, shards = wb.make_plan(scope, metadata, None, load_packs(), common_library())
        policy = pw.make_policy(meta, ['MODEL-A', 'MODEL-B'], 2)['passes']
        pw.validate_passes(policy, scope)
        new, _ = wb.make_plan(scope, metadata, None, load_packs(), common_library(), passes=policy)
        self.assertEqual(meta['obligationSetDigest'], new['obligationSetDigest'])
        with self.assertRaises(ValueError):
            wb.make_plan(scope, metadata, None, load_packs(), common_library(),
                         passes=[dict(policy[0], expectedObligationSetDigest='wrong')])

    def test_targeted_pass_and_isolation_binding(self):
        inputs = dict(scopeId='S', projectId='P', snapshotId='V', profileId='F',
            occurrences=[dict(occurrenceId='O', order=0, tokens=100, groupId='G',
                              status='available', version=1, digest='D')],
            obligations=[dict(occurrenceId='O', perspectiveId=p, revision=1) for p in ('A', 'B')],
            passes=[dict(passId='all', role='extract'), dict(passId='focus', role='focus', perspectiveIds=['B'])])
        plan = planner.plan_tasks(inputs)
        self.assertEqual(planner.check_assignment(plan), [])
        focused = [e['perspectiveId'] for t in plan['tasks'] if t['passId'] == 'focus' for e in t['primary']]
        self.assertEqual(focused, ['B'])
        with self.assertRaises(ValueError):
            pw.validate_passes([dict(passId='x', role='review', mode='DIFFERENTIAL_REVIEW')], {})

    def test_preparation_rejects_reused_session(self):
        shard = dict(plan=dict(passes=[dict(passId=p, mode='INDEPENDENT_EXTRACTION', modelProfileRef='M',
            promptRevision='extract-v1', segmentationRevision='S') for p in ('A', 'B')],
            tasks=[dict(taskId='T1', passId='A'), dict(taskId='T2', passId='B')]))
        with tempfile.TemporaryDirectory() as tmp:
            ledger = RunLedger(Path(tmp) / 'r.sqlite3')
            try:
                ledger.create_plan('P', 'D', {t: dict(scope_digest='S', obligations=['K']) for t in ('T1', 'T2')})
                leases = {}
                for t in ('T1', 'T2'):
                    _, att, gen = ledger.lease('w', 0, 100, task_id=t)
                    ledger.start(att, gen)
                    leases[t] = (att, gen)
                def package(root, snap, profile, task, shard):
                    return dict(package=dict(digest='pkg-' + task), attempt=leases[task][0],
                        generation=leases[task][1], isolation=dict(blindInput=True, sessionIsolation='UNKNOWN'))
                with patch('pass_workbench.blind_package', side_effect=package):
                    pw.action(tmp, 'S', 'P', 'T1', shard, ledger, 'pass-prepare', 'w', 'prepare',
                              dict(packageDigest='pkg-T1', sessionRef='session'))
                    pw.require_prepared(ledger, shard, shard['plan']['tasks'][0], leases['T1'][0])
                    with self.assertRaises(ValueError):
                        pw.action(tmp, 'S', 'P', 'T2', shard, ledger, 'pass-prepare', 'w', 'prepare',
                                  dict(packageDigest='pkg-T2', sessionRef='session'))
                    pw.action(tmp, 'S', 'P', 'T1', shard, ledger, 'pass-contaminate', 'reviewer', 'prior answer seen',
                              dict(attempt=leases['T1'][0], evidence='shared conversation'))
                    with self.assertRaises(ValueError):
                        pw.require_prepared(ledger, shard, shard['plan']['tasks'][0], leases['T1'][0])
            finally:
                ledger.close()
