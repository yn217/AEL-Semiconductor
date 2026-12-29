"""Change impact review compares snapshot hashes and cites only current source."""
import json, shutil, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import model_loader, serve
import change_impact
from task_router import ProviderSpec

def _approved_policy():
    import ai_policy_gate
    policy={'policyId':'POL-LOCAL-IMPACT-FIXTURE','forbidden':{},'obligations':[],'requiredObligationIds':[],
        'noRequiredChecks':True,'approved':True,'approvedBy':'fixture-reviewer'}
    policy['policyDigest']=ai_policy_gate.policy_digest(policy)
    return policy

class ImpactProvider:
    provider_id='MODEL-B'; model_id='Local-Impact-Fixture'; is_local=True
    ai_policy=_approved_policy()
    def generate(self, task, assignment):
        ref,payload=assignment.contexts[0]
        lines=payload.decode('utf8').splitlines()
        index=next(i for i,line in enumerate(lines) if line.strip() and len(line)<1000)
        quote=lines[index]
        import json
        identity=json.loads(task.preamble.decode('utf8'))
        related=[identity['impactedTraces'][0]['id'] if identity['impactedTraces'] else identity['changedRecords'][0]['id']]
        return {'taskId':task.task_id,'snapshotId':task.snapshot_id,'profileId':task.profile_id,
            'templateVersion':'local-impact-test-v1','generatedAt':'2026-12-16T10:00:00Z',
            'summary':'The changed source remains linked to a FIFO requirement and its verification pattern.',
            'findings':[{'artifactId':ref.artifact_id,'rangeId':ref.range_id,
                'span':{'startLine':ref.start_line+index,'startColumn':1,
                    'endLine':ref.start_line+index,'endColumn':len(quote)+1},
                'quote':quote,'relatedIds':related,'risk':'medium',
                'concern':'Recheck the linked admission condition against the checkpoint.',
                'recommendedChecks':['Rerun the directed full/empty regression.']}], 'unresolved':[]}

class ChangeImpactTests(unittest.TestCase):
    def test_spec_rtl_and_verification_source_revisions_report_impact(self):
        import reviews
        for artifact in ('ART-SPEC', 'ART-RTL', 'ART-SVA'):
            with self.subTest(artifact=artifact), tempfile.TemporaryDirectory() as tmp:
                project = shutil.copytree(ROOT / 'examples/sync_fifo', Path(tmp) / 'fixture',
                                         ignore=shutil.ignore_patterns('.sael-cache'))
                model = model_loader.load(project, verify=True)
                trace = next(t for t in model.by_kind['Trace'] if reviews.describe(model, t)['canApprove'])
                state = reviews.describe(model, trace)
                review_id = reviews.write(project, model, '/api/v1/reviews', dict(
                    profileId=model.profile, expectedSnapshotId=model.snapshot_id, targetId=trace['id'],
                    targetDigest=state['targetDigest'], decision='approved', reason='Baseline review'))
                baseline = model_loader.load(project, verify=True)
                review_path = project / '.sael/reviews' / (review_id + '.json')
                original = review_path.read_bytes()
                source = project / baseline.records[artifact]['path']
                with source.open('ab') as stream:
                    stream.write(b'\n// revision for impact review\n')
                current = model_loader.load(project, previous=baseline, verify=True)
                rows = {row['id']: row for row in change_impact.compare(baseline, current)}
                self.assertEqual(rows[artifact]['change'], 'source_changed')
                self.assertEqual(rows[artifact]['requiredAction'], 'reparse')
                self.assertEqual(review_path.read_bytes(), original)
                self.assertEqual(current.records[review_id]['decision'], 'approved')

    def test_review_actions_preserve_uncertainty_and_removed_targets(self):
        cases = [
            ("Anchor", True, "unchanged", "investigate"),
            ("Anchor", True, "changed", "relink"),
            ("Anchor", True, "unresolved", "reparse"),
            ("Anchor", False, "removed", "relink"),
            ("Trace", False, None, "relink"),
            ("Trace", True, None, "review"),
            ("EvidenceRun", True, None, "retest"),
            ("VerificationPattern", True, None, "retest"),
            ("Requirement", True, None, "review"),
        ]
        for kind, present, state, expected in cases:
            with self.subTest(kind=kind, present=present, state=state):
                self.assertEqual(change_impact.review_action(kind, present, state), expected)

    def test_incremental_review_reuses_unchanged_record_identity(self):
        import task_router
        with tempfile.TemporaryDirectory() as tmp:
            project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture')
            baseline=model_loader.load(project, verify=True)
            rtl=project/'rtl/sync_fifo.sv'
            with rtl.open('ab') as stream: stream.write(b'\n// impact revision\n')
            current=model_loader.load(project, previous=baseline, verify=True)
            rows=change_impact.compare(baseline,current)
            self.assertTrue(any(row['requiredAction']=='review' for row in rows))
            self.assertTrue(any(row['requiredAction']=='retest' for row in rows))
            shared={id(record) for key,record in baseline.records.items()
                    if current.records.get(key) is record}
            self.assertTrue(shared)
            with patch.object(model_loader, 'digest', wraps=model_loader.digest) as digest:
                task, _=task_router.prepare_change_impact_task(baseline,current,'TASK-INCREMENTAL')
            self.assertFalse(any(id(call.args[0]) in shared for call in digest.call_args_list))
            coverage=json.loads(task.preamble)['sourceCoverage']
            self.assertEqual(coverage['ART-RTL']['sourceBytes'],rtl.stat().st_size)
            self.assertGreater(coverage['ART-RTL']['coveredBytes'],0)

    def test_snapshot_change_reports_advisory_impact_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
            baseline=model_loader.load(project)
            rtl=project/'rtl/sync_fifo.sv';rtl.write_text(rtl.read_text(encoding='utf8')+'\n// changed for impact review\n',encoding='utf8')
            current=model_loader.load(project,full=True)
            provider=ImpactProvider()
            server=SimpleNamespace(project=project,profile=None,
                task_providers=(ProviderSpec('MODEL-B',provider.model_id,frozenset({'review_change_impact'}),
                    600_000,frozenset({'internal'}),is_local=True),),
                task_adapters={'MODEL-B':provider},external_send_enabled=False)
            state=serve.State(server);state.versions=(current,baseline)
            plan=state.plan_change_impact({'snapshotId':current.snapshot_id})
            self.assertEqual(plan['status'],'queued')
            self.assertEqual(plan['baselineSnapshotId'],baseline.snapshot_id)
            self.assertGreater(plan['impactedTraceCount'],0)
            identity=json.loads(state.task_plans[plan['taskId']][1].preamble)
            trace_ids=[item['id'] for item in identity['impactedTraces']]
            self.assertEqual(len(trace_ids),len(set(trace_ids)))
            accepted=state.execute_change_impact({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
            for _ in range(300):
                job=state.task_job(accepted['jobId'],plan['snapshotId'])
                if job['state'] in {'completed','failed'}: break
                time.sleep(.01)
            self.assertEqual(job['state'],'completed',job['diagnostics'])
            self.assertTrue(job['data']['reports'],job['data']['diagnostics'])
            report=job['data']['reports'][0]
            self.assertEqual(report['baselineSnapshotId'],baseline.snapshot_id)
            self.assertEqual(report['findings'][0]['risk'],'medium')
            self.assertIn('previous source body is not retained',report['limitations'][0])
            self.assertFalse((project/'.sael/reviews').exists())

    def test_unrelated_spec_line_reports_no_requirement_or_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
            baseline=model_loader.load(project)
            spec=project/'specs/fifo.md'
            spec.write_text(spec.read_text(encoding='utf8')+'\nUnrelated note.\n',encoding='utf8')
            current=model_loader.load(project,full=True)
            rows=change_impact.compare(baseline,current)
            self.assertEqual({row['kind'] for row in rows},{'Artifact','Anchor'})
            anchors=[row for row in rows if row['kind']=='Anchor']
            self.assertTrue(anchors)
            self.assertEqual({row['change'] for row in anchors},{'review_candidate'})
            self.assertEqual({row['requiredAction'] for row in anchors},{'investigate'})

    def test_requirement_only_change_uses_related_current_source_as_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
            baseline=model_loader.load(project)
            req=next(r for r in baseline.by_kind['Requirement'])
            path=project/'.sael/requirements'/f"{req['id']}.json"
            import json
            record=json.loads(path.read_text(encoding='utf8'))
            record['statement'] += ' The reset behavior is explicitly reviewed.'
            path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
            current=model_loader.load(project,full=True)
            task,contexts=__import__('task_router').prepare_change_impact_task(baseline,current,'TASK-GRAPH-ONLY')
            identity=json.loads(task.preamble.decode('utf8'))
            self.assertEqual(identity['changedArtifacts'],[])
            self.assertIn(req['id'],{r['id'] for r in identity['changedRecords']})
            self.assertTrue(identity['evidenceArtifacts'])
            self.assertTrue(contexts)

if __name__=='__main__': unittest.main()
