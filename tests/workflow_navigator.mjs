import assert from 'node:assert/strict'
import {workflows,scenarios,scenarioPane,nextWorkflowIds,workflowForScenario,scenarioTrace,createWorkflowDraftStore,workflowTargetKey} from '../viewer/components/workflow-navigator.mjs'

assert.equal(workflows.length,8)
assert.equal(scenarios.length,20)
assert.equal(new Set(scenarios.map(s=>s.id)).size,20)
for(const w of workflows){
  assert.ok(w.scenarios.every(n=>scenarios.some(s=>s.number===n)))
  assert.ok(w.next.every(id=>workflows.some(v=>v.id===id)))
}
for(const s of scenarios)assert.ok(s.goal&&s.actions.length)
for(const s of scenarios){
  const trace=scenarioTrace(s.id)
  assert.ok(trace.workflows.length&&trace.obligations.length)
  assert.ok(trace.obligations.every(o=>o.microStepId&&o.componentId&&o.reviewState==='PROPOSED'))
}
assert.equal(scenarioTrace('unknown').obligations.length,0)
assert.deepEqual(scenarios.find(s=>s.id==='SC-02').actions.map(([,id])=>id),[
  'project-open','specification-inventory-open','source-inventory-open','mode-spec'
])
assert.equal(scenarioPane(12),'sva')
assert.equal(scenarioPane(13),'evidence')
assert.equal(scenarioPane(19),null)
assert.equal(scenarioPane(20),null)
assert.deepEqual(nextWorkflowIds('WF01'),['WF02','WF03'])
assert.deepEqual(nextWorkflowIds('unknown'),[])
assert.equal(workflowForScenario(3,'WF03').id,'WF03')
assert.equal(workflowForScenario(3,'WF02').id,'WF02')
assert.equal(workflowForScenario(3,'WF08').id,'WF02')
assert.equal(workflowForScenario(-1,'WF03'),null)
const storage=new Map(),adapter={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)}
const context={project:'p',profile:'f',snapshot:'r'}
const a=workflowTargetKey({requirement:'R1'}),b=workflowTargetKey({requirement:'R2'})
const first=createWorkflowDraftStore(adapter,{...context,target:a})
first.set('SC-01',{version:0,state:'IN_PROGRESS',note:'draft',refs:[]})
assert.equal(createWorkflowDraftStore(adapter,{...context,target:b}).get('SC-01'),undefined)
assert.equal(createWorkflowDraftStore(adapter,{...context,target:a}).get('SC-01').note,'draft')
