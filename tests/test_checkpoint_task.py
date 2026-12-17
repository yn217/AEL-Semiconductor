"""Checkpoint link task persists only a human-reviewed draft Trace."""
import json, shutil, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import model_loader, serve
from task_router import ProviderSpec

class CheckpointProvider:
    provider_id='MODEL-B'; model_id='Local-Checkpoint-Fixture'; is_local=True
    def generate(self, task, assignment):
        ref,payload=assignment.contexts[0]
        lines=payload.decode('utf8').splitlines()
        line=next((i for i,value in enumerate(lines) if value.strip() and len(value)<1000),0)
        quote=lines[line]
        return {'taskId':task.task_id,'snapshotId':task.snapshot_id,'profileId':task.profile_id,
            'templateVersion':'local-checkpoint-test-v1','generatedAt':'2026-12-16T10:00:00Z',
            'unresolved':[], 'proposals':[{'checkpointId':'CP-01','relation':'observed_by',
                'targetArtifactId':'ART-SVA','rangeId':ref.range_id,
                'span':{'startLine':ref.start_line+line,'startColumn':1,
                    'endLine':ref.start_line+line,'endColumn':len(quote)+1},
                'quote':quote,'role':'assertion','rationale':'Assertion observes ordered response.',
                'limitations':['No formal run executed.']}]}

class CheckpointTaskTests(unittest.TestCase):
    def test_draft_requires_human_reason_and_stays_unapproved(self):
        with tempfile.TemporaryDirectory() as tmp:
            project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
            provider=CheckpointProvider()
            server=SimpleNamespace(project=project,profile=None,
                task_providers=(ProviderSpec('MODEL-B',provider.model_id,frozenset({'propose_checkpoint_links'}),
                    600_000,frozenset({'internal'}),is_local=True),),
                task_adapters={'MODEL-B':provider},external_send_enabled=False)
            state=serve.State(server); model=model_loader.load(project); state.versions=(model,)
            plan=state.plan_checkpoint_links({'snapshotId':model.snapshot_id,'patternId':'VP-FIFO-001-01','artifactId':'ART-SVA'})
            self.assertEqual(plan['status'],'queued')
            accepted=state.execute_checkpoint_links({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
            for _ in range(300):
                job=state.task_job(accepted['jobId'],plan['snapshotId'])
                if job['state'] in {'completed','failed'}: break
                time.sleep(.01)
            self.assertEqual(job['state'],'completed',job['diagnostics'])
            candidate=job['data']['proposals'][0]
            self.assertEqual(candidate['from']['fieldId'],'CP-01')
            self.assertFalse((project/'.sael/traces'/(candidate['id']+'.json')).exists())
            with self.assertRaises(ValueError):
                state.save_checkpoint_link_candidate({'taskId':plan['taskId'],'snapshotId':plan['snapshotId'],
                    'traceId':candidate['id'],'reason':' '})
            saved=state.save_checkpoint_link_candidate({'taskId':plan['taskId'],'snapshotId':plan['snapshotId'],
                'traceId':candidate['id'],'reason':'引用とcheckpointの観測信号が対応することを確認した'})
            self.assertEqual(saved['data']['recordId'],candidate['id'])
            updated=model_loader.load(project)
            trace=updated.records[candidate['id']]
            self.assertEqual(trace['lifecycle'],'draft')
            self.assertEqual(trace['relation'],'observed_by')
            self.assertEqual(trace['extensions']['candidateReview']['reason'],
                '引用とcheckpointの観測信号が対応することを確認した')
            self.assertTrue(trace['extensions']['sourceQuote'])
            self.assertNotIn(trace['id'],{review['targetId'] for review in updated.by_kind['Review']})

if __name__=='__main__': unittest.main()
