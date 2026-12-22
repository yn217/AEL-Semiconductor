import json, shutil, sys, tempfile, time, unittest, threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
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
 def test_specification_windows_prefer_paragraph_boundaries(self):
  from source_index import open_source
  from task_router import prepare_requirement_task
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'spec.md'
   first=b'Requirement one has two lines.\r\nKeep this rule.\r\n \r\n'
   content=first+b'Requirement two starts here.\r\nIts condition follows.\r\n'
   path.write_bytes(content)
   model=SimpleNamespace(records={'ART-SPEC':{'kind':'Artifact','artifactKind':'spec'}},
       sources={'ART-SPEC':open_source(path)},config={'projectId':'DEMO'},snapshot_id='a'*64,profile='default')
   _,context=prepare_requirement_task(model,'ART-SPEC','TASK-SPEC',max_slice_bytes=64)
   self.assertEqual(context.slices[0].end_byte,len(first))
   self.assertEqual(b''.join(content[r.start_byte:r.end_byte] for r in context.slices),content)

 def test_specification_windows_preserve_line_boundaries(self):
  from source_index import open_source
  from task_router import prepare_requirement_task
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'spec.md'
   content=('要求一の仕様を記載する。\r\n要求二の仕様を記載する。\r\n'*5).encode('utf8')
   path.write_bytes(content)
   source=open_source(path)
   model=SimpleNamespace(records={'ART-SPEC':{'kind':'Artifact','artifactKind':'spec'}},
       sources={'ART-SPEC':source},config={'projectId':'DEMO'},snapshot_id='a'*64,profile='default')
   _,context=prepare_requirement_task(model,'ART-SPEC','TASK-SPEC',max_slice_bytes=64)
   self.assertTrue(context.complete)
   self.assertEqual(b''.join(content[r.start_byte:r.end_byte] for r in context.slices),content)
   self.assertTrue(all(content[r.end_byte-1:r.end_byte]==b'\n' for r in context.slices))
   self.assertTrue(all(r.size_bytes<=64 for r in context.slices))

 def test_silent_provider_leaves_ranges_unprocessed(self):
  class SilentProvider(LocalRequirementProvider):
   def generate(self,task,assignment):
    response=super().generate(task,assignment)
    response['candidates']=[]
    return response
  with tempfile.TemporaryDirectory() as tmp:
   project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
   server=SimpleNamespace(project=project,profile=None,
    task_providers=(ProviderSpec('MODEL-B','Fixture',frozenset({'extract_requirement'}),500_000,frozenset({'internal'}),is_local=True),),
    task_adapters={'MODEL-B':SilentProvider()},external_send_enabled=False)
   state=serve.State(server);model=model_loader.load(project);state.versions=(model,)
   plan=state.plan_requirement_task({'snapshotId':model.snapshot_id,'artifactId':'ART-SPEC','maxSliceBytes':2048})
   ref=state.execute_requirement_task({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
   for _ in range(300):
    job=state.task_job(ref['jobId'],model.snapshot_id,compact=True)
    if job['state'] in {'completed','failed'}:break
    time.sleep(.01)
   self.assertEqual(job['state'],'completed',job['diagnostics'])
   self.assertEqual(job['data']['status'],'incomplete_search')
   self.assertGreater(job['data']['unprocessedRangeCount'],0)

 def test_output_limit_preserves_unprocessed_ranges(self):
  with tempfile.TemporaryDirectory() as tmp:
   project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
   server=SimpleNamespace(project=project,profile=None,
    task_providers=(ProviderSpec('MODEL-B','Fixture',frozenset({'extract_requirement'}),500_000,frozenset({'internal'}),is_local=True),),
    task_adapters={'MODEL-B':LocalRequirementProvider()},external_send_enabled=False)
   state=serve.State(server);model=model_loader.load(project);state.versions=(model,)
   with patch.object(serve.task_router,'MAX_RTL_PLAN_RANGES',1):
    with self.assertRaisesRegex(ValueError,'range limit'):
     serve.task_router.prepare_requirement_task(model,'ART-SPEC','TASK-TEST',max_slice_bytes=1024)
   canceled=threading.Event();canceled.set()
   with self.assertRaises(serve.source_index.IndexCancelled):
    serve.task_router.prepare_requirement_task(model,'ART-SPEC','TASK-TEST',cancel_event=canceled)
   ref=state.start_rtl_plan({'snapshotId':model.snapshot_id,'artifactId':'ART-SPEC'},kind='requirements')
   with self.assertRaises(serve.Changed):state.rtl_plan_job(ref['jobId'],model.snapshot_id)
   for _ in range(300):
    preview=state.rtl_plan_job(ref['jobId'],model.snapshot_id,kind='requirements')
    if preview['state'] in {'completed','failed','canceled'}:break
    time.sleep(.01)
   self.assertEqual(preview['state'],'completed',preview)
   self.assertIn('assignmentCount',preview['result'])
   self.assertNotIn('ranges',preview['result']['assignments'][0])
   task=state.task_plans[preview['result']['taskId']][2]
   self.assertEqual(serve._rtl_plan_page(task,state.task_adapters,assignment=0)['total'],len(task.assignments[0].slices))
   plan=state.plan_requirement_task({'snapshotId':model.snapshot_id,'artifactId':'ART-SPEC','maxSliceBytes':1024})
   self.assertGreaterEqual(len(plan['assignments']),1)
   with patch.object(serve.task_router,'execute_requirement_assignment',return_value={'proposals':[{}]*101}) as execute:
    ref=state.execute_requirement_task({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
    for _ in range(300):
     job=state.task_job(ref['jobId'],model.snapshot_id,compact=True)
     if job['state'] in {'completed','failed'}:break
     time.sleep(.01)
   self.assertEqual(job['state'],'completed',job['diagnostics'])
   self.assertEqual(job['data']['status'],'incomplete_search')
   self.assertEqual(len(job['data']['proposals']),100)
   self.assertGreater(job['data']['unprocessedRangeCount'],0)
   page=serve._rtl_job_range_page(state.task_jobs[ref['jobId']],0,2)
   self.assertEqual(page['total'],job['data']['unprocessedRangeCount'])
   self.assertLessEqual(len(page['items']),2)
 def test_plan_execute_and_confirmed_draft_save(self):
  with tempfile.TemporaryDirectory() as tmp:
   project=shutil.copytree(ROOT/'examples/sync_fifo',Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
   adapter=LocalRequirementProvider(); server=SimpleNamespace(project=project,profile=None,
    task_providers=(ProviderSpec('MODEL-B','Fixture',frozenset({'extract_requirement'}),500_000,frozenset({'internal'}),is_local=True),),
    task_adapters={'MODEL-B':adapter},external_send_enabled=False)
   state=serve.State(server); model=model_loader.load(project); state.versions=(model,)
   plan=state.plan_requirement_task({'snapshotId':model.snapshot_id,'artifactId':'ART-SPEC','maxSliceBytes':2048})
   self.assertEqual(plan['status'],'queued');self.assertEqual(plan['assignments'][0]['providerId'],'MODEL-B')
   assigned=state.task_plans[plan['taskId']][2].assignments[0].slices
   self.assertGreater(len(assigned),1)
   jobref=state.execute_requirement_task({'taskId':plan['taskId'],'snapshotId':plan['snapshotId']})
   for _ in range(300):
    job=state.task_job(jobref['jobId'],plan['snapshotId'])
    if job['state'] in {'completed','failed'}:break
    time.sleep(.01)
   self.assertEqual(job['state'],'completed',job['diagnostics'])
   candidate=job['data']['proposals'][0];record=candidate['record']
   remaining={r['rangeId'] for r in job['data']['unprocessedRanges']}
   self.assertNotIn(assigned[0].range_id,remaining)
   self.assertTrue(all(ref.range_id in remaining for ref in assigned[1:]))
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
