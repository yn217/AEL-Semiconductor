import json, shutil, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import model_loader, serve
from task_router import ProviderSpec
class LocalRequirementProvider:
    provider_id='MODEL-B'; model_id='Fixture'; is_local=True
    def generate(self,task,assignment):
        ref,raw=assignment.contexts[0]; source=raw.decode('utf8'); quote=source.splitlines()[0]
        return {'taskId':task.task_id,'snapshotId':task.snapshot_id,'profileId':task.profile_id,
            'templateVersion':'requirement-test-v1','generatedAt':'2026-12-16T10:00:00Z',
            'candidates':[{'title':'Spec title','statement':'Informative requirement extracted from title.',
              'verificationScope':'informative','requiredRelations':[],'acceptance':[],
              'applicability':{'profiles':[task.profile_id],'condition':'Always'},'rangeId':ref.range_id,
              'span':{'startLine':1,'startColumn':1,'endLine':1,'endColumn':len(quote)+1},'quote':quote}],
            'unresolved':[]}
class RequirementTaskTests(unittest.TestCase):
 def test_plan_execute_and_confirmed_draft_save(self):
  with tempfile.TemporaryDirectory() as tmp:
   project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
   adapter=LocalRequirementProvider(); server=SimpleNamespace(project=project,profile=None,
    task_providers=(ProviderSpec('MODEL-B','Fixture',frozenset({'extract_requirement'}),500_000,frozenset({'internal'}),is_local=True),),
    task_adapters={'MODEL-B':adapter},external_send_enabled=False)
   state=serve.State(server); model=model_loader.load(project); state.versions=(model,)
   plan=state.plan_requirement_task({'snapshotId':model.snapshot_id,'artifactId':'ART-SPEC','maxSliceBytes':2048})
   self.assertEqual(plan['status'],'queued');self.assertEqual(plan['assignments'][0]['providerId'],'MODEL-B')
   jobref=state.execute_requirement_task({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
   for _ in range(300):
    job=state.task_job(jobref['jobId'],plan['snapshotId'])
    if job['state'] in {'completed','failed'}:break
    time.sleep(.01)
   self.assertEqual(job['state'],'completed',job['diagnostics'])
   candidate=job['data']['proposals'][0];record=candidate['record']
   self.assertEqual(record['kind'],'Requirement');self.assertEqual(record['lifecycle'],'draft')
   self.assertEqual(candidate['quote'],record['extensions']['aiProposal']['sourceQuote'])
   tampered=dict(record);tampered['extensions']=dict(record['extensions'])
   tampered['extensions']['aiProposal']=dict(record['extensions']['aiProposal'],sourceQuote='fabricated')
   with self.assertRaisesRegex(ValueError,'quote does not match'):
    import reviews
    reviews._requirement_proposal(model,tampered,[candidate['anchor']],'checked')
   with self.assertRaises(ValueError):state.save_requirement_candidate({'taskId':plan['taskId'],'snapshotId':plan['snapshotId'],'requirementId':record['id'],'reason':' '})
   saved=state.save_requirement_candidate({'taskId':plan['taskId'],'snapshotId':plan['snapshotId'],'requirementId':record['id'],'reason':'Verified exact source evidence.'})
   self.assertTrue((project/'.sael/requirements'/record['id']/(record['id']+'.json')).exists())
   self.assertTrue(saved['data']['recordId']==record['id'])
if __name__=='__main__':unittest.main()
