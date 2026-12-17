"""Specification extraction viewer path and evidence-first draft save."""
import shutil, sys, tempfile
from pathlib import Path
from threading import Thread
from playwright.sync_api import expect, sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import serve
from task_router import ProviderSpec
class RequirementAdapter:
 provider_id='MODEL-B';model_id='Local-Requirement';is_local=True
 def generate(self,task,assignment):
  ref,raw=assignment.contexts[0];quote=raw.decode('utf8').splitlines()[0]
  return {'taskId':task.task_id,'snapshotId':task.snapshot_id,'profileId':task.profile_id,
   'templateVersion':'viewer-requirement-v1','generatedAt':'2026-12-16T10:00:00Z',
   'candidates':[{'title':'Extracted specification heading','statement':'Informative heading retained as context.',
    'verificationScope':'informative','requiredRelations':[],'acceptance':[],
    'applicability':{'profiles':[task.profile_id],'condition':'Always'},'rangeId':ref.range_id,
    'span':{'startLine':1,'startColumn':1,'endLine':1,'endColumn':len(quote)+1},'quote':quote}],
   'unresolved':[]}
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
 project=shutil.copytree(serve.PROJECT,Path(tmp)/'fixture',ignore=shutil.ignore_patterns('.sael-cache'))
 with serve.ThreadingHTTPServer(('127.0.0.1',0),serve.Handler) as server:
  server.project,server.profile=project,None
  server.task_providers=(ProviderSpec('MODEL-B','Local-Requirement',frozenset({'extract_requirement'}),500_000,frozenset({'internal'}),is_local=True),)
  server.task_adapters={'MODEL-B':RequirementAdapter()};server.state=serve.State(server)
  server.state.refresh();thread=Thread(target=server.serve_forever,daemon=True);thread.start()
  browser=pw.chromium.launch(channel='msedge',headless=True)
  try:
   page=browser.new_page(viewport={'width':1440,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f"http://127.0.0.1:{server.server_port}/");page.locator('#spec .raw').first.wait_for()
   page.locator('#ai-open').click();page.locator('#task-dialog [data-kind]').select_option('extract_requirement')
   page.locator('#task-dialog [data-artifact]').select_option('ART-SPEC')
   page.locator('#task-dialog [data-plan]').click();expect(page.locator('#task-dialog [data-assignments]')).to_contain_text('MODEL-B')
   page.locator('#task-dialog [data-run]').click()
   card=page.locator('#task-dialog [data-candidates] article').first;expect(card).to_contain_text('Informative heading retained')
   expect(card.locator('blockquote')).to_contain_text('同期FIFO機能仕様')
   save=card.locator('button');expect(save).to_be_disabled()
   card.locator('input[type=text]').fill('Verified quote and scope against source.')
   card.locator('input[type=checkbox]').check();expect(save).to_be_enabled()
   with page.expect_response(lambda r:r.url.endswith('/api/v1/tasks/requirements/save') and r.request.method=='POST') as response:save.click()
   assert response.value.status==200
   updated=server.state.versions[0];requirements=[r for r in updated.by_kind['Requirement'] if r.get('extensions',{}).get('aiProposal')]
   assert len(requirements)==1 and requirements[0]['lifecycle']=='draft'
   assert requirements[0]['sourceAnchors'][0] in updated.resolved
   assert not updated.by_kind['Review']
   assert not errors,errors
  finally:
   browser.close();server.shutdown();thread.join(timeout=2)
print('spec extraction viewer: PASS')
