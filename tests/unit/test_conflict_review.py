"""Independent review with rationale withheld and source-bound findings."""
import json,shutil,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import model_loader,serve
import task_router
from ai_policy_gate import PolicyNotReady, policy_digest
from task_router import ProviderSpec
class Reviewer:
 provider_id='MODEL-B';model_id='Local-Reviewer';is_local=True
 ai_policy=dict(approved=True,approvedBy='test-reviewer',requiredObligationIds=['R1'],
                obligations=[dict(id='R1',applicability='applies')])
 ai_policy['policyDigest']=policy_digest(ai_policy)
 def generate(self,task,assignment):
  assert b'rationale' not in task.preamble and b'confidence' not in task.preamble
  ref,raw=assignment.contexts[0];quote=raw.decode('utf8').splitlines()[0]
  return {'taskId':task.task_id,'snapshotId':task.snapshot_id,'profileId':task.profile_id,
   'templateVersion':'independent-review-test-v1','generatedAt':'2026-12-16T10:00:00Z',
   'verdict':'contradicted','summary':'One cited RTL condition may not satisfy the requirement.',
   'limitations':['No simulation or formal execution performed.'],
   'findings':[{'sourceKind':'rtl','rangeId':ref.range_id,'anchorId':None,
    'span':{'startLine':ref.start_line,'startColumn':1,'endLine':ref.start_line,'endColumn':len(quote)+1},
    'quote':quote,'category':'missing_condition','severity':'medium',
    'issue':'The reviewed condition may omit a required case.','impact':'The specified case could be accepted incorrectly.'}]}
class ConflictReviewTests(unittest.TestCase):
 def test_rationale_blind_review_is_source_bound_and_advisory(self):
  with tempfile.TemporaryDirectory() as tmp:
   project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
   adapter=Reviewer();server=SimpleNamespace(project=project,profile=None,
    task_providers=(ProviderSpec('MODEL-B','Local-Reviewer',frozenset({'review_conflict'}),500_000,frozenset({'internal'}),is_local=True),),
    task_adapters={'MODEL-B':adapter},external_send_enabled=False)
   state=serve.State(server);model=model_loader.load(project);state.versions=(model,)
   plan=state.plan_conflict_review({'snapshotId':model.snapshot_id,'traceId':'TR-RTL-001'})
   self.assertEqual(plan['status'],'queued');self.assertEqual(plan['assignments'][0]['providerId'],'MODEL-B')
   _,task,route,contexts=state.task_plans[plan['taskId']]
   assignment=route.assignments[0]
   material=task_router.TaskRouter.materialize(task,route,assignment,lambda ref:contexts[ref.range_id])
   denied=Reviewer();denied.ai_policy=None
   with self.assertRaises(PolicyNotReady):
    task_router.execute_conflict_review_assignment(model,task,route,assignment,lambda ref:contexts[ref.range_id],denied)
   forged=adapter.generate(task,material);forged['findings'][0]=dict(forged['findings'][0],quote='fabricated source quote')
   with self.assertRaisesRegex(ValueError,'quote does not match'):
    task_router.validate_conflict_review_response(model,task,route,assignment,material,forged)
   queued=state.execute_conflict_review({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
   for _ in range(300):
    job=state.task_job(queued['jobId'],plan['snapshotId'])
    if job['state'] in {'completed','failed'}:break
    time.sleep(.01)
   self.assertEqual(job['state'],'completed',job['diagnostics'])
   self.assertEqual(job['data']['verdict'],'contradicted',job['data'])
   result=job['data']['reviews'][0];self.assertEqual(result['targetId'],'TR-RTL-001')
   self.assertEqual(result['requirementId'],model.records['TR-RTL-001']['from']['id'])
   self.assertIn(result['findings'][0]['artifactId'],model.sources)
   self.assertEqual(result['findings'][0]['quoteCheck'],'exact_match')
   self.assertEqual(result['findings'][0]['semanticSupport'],'not_evaluated')
   self.assertEqual(result['findings'][0]['humanApproval'],'not_reviewed')
   self.assertIn(result['findings'][0]['rangeId'],[r['rangeId'] for a in plan['assignments'] for r in a['ranges']])
   self.assertFalse(any(x.get('targetId')=='TR-RTL-001' for x in model.by_kind['Review']))
   self.assertFalse(list((project/'.sael/reviews').glob('AI-*')) if (project/'.sael/reviews').exists() else [])
if __name__=='__main__':unittest.main()
