import test from 'node:test'
import assert from 'node:assert/strict'
import {createWorkflowDraftStore,workflowDraftComparison} from '../viewer/components/workflow-navigator.mjs'

test('three-way comparison preserves independent changes and flags competing edits',()=>{
  const base={state:'IN_PROGRESS',note:'old',refs:[]}
  const local={state:'BLOCKED',note:'mine',refs:[]}
  const current={state:'IN_PROGRESS',note:'theirs',refs:['REQ-1']}
  const diff=workflowDraftComparison(base,local,current)
  assert.deepEqual([diff.state.kind,diff.note.kind,diff.refs.kind],['draft','conflict','current'])
  assert.equal(workflowDraftComparison(null,local,current).state.kind,'conflict')
})
import {createSelectionContext,createSelectionHistory} from '../viewer/state/selection-context.mjs'

test('workflow drafts survive reload only in the same snapshot and profile',()=>{
  const values=new Map(),storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)}
  const context={project:'P',profile:'F',snapshot:'S'}
  const draft={version:2,state:'BLOCKED',note:'根拠確認',refs:['REQ-1']}
  const first=createWorkflowDraftStore(storage,context)
  assert.equal(first.set('SC-01',draft),true)
  assert.equal(first.set('SC-01',{...draft,version:-1}),false)
  assert.deepEqual(createWorkflowDraftStore(storage,context).get('SC-01'),draft)
  assert.equal(createWorkflowDraftStore(storage,{...context,snapshot:'OLD'}).get('SC-01'),undefined)
  first.delete('SC-01')
  assert.equal(createWorkflowDraftStore(storage,context).get('SC-01'),undefined)
})

test('explicit draft retention reports storage failures while keeping the local draft',()=>{
  const storage={getItem:()=>null,setItem:()=>{throw Error('quota')}}
  const store=createWorkflowDraftStore(storage,{project:'P',profile:'F',snapshot:'S'})
  const draft={version:1,state:'BLOCKED',note:'確認待ち',refs:[]}
  assert.equal(store.set('SC-01',draft,{requirePersistence:true}),false)
  assert.deepEqual(store.get('SC-01'),draft)
  assert.equal(createWorkflowDraftStore(null,{project:'P',profile:'F',snapshot:'S'})
    .set('SC-01',draft,{requirePersistence:true}),false)
})

test('selection history restores positions and fences pending requests across contexts',()=>{
  const s=createSelectionContext({project:'P',profile:'F',revisionId:'S'})
  const history=createSelectionHistory(s,3)
  s.select('Requirement','REQ-A');s.pane('rtl','Artifact','RTL-A',
    {startLine:2,startColumn:1,endLine:3,endColumn:1});history.visit()
  s.select('Requirement','REQ-B');history.visit()
  const pending=s.begin('read')
  assert.equal(history.back(),true)
  assert.equal(pending.signal.aborted,true)
  assert.equal(s.value().primary.id,'REQ-A')
  assert.equal(s.value().panes.rtl.id,'RTL-A')
  assert.equal(history.forward(),true)
  s.context({project:'P',profile:'OTHER',revisionId:'S'})
  assert.equal(history.back(),false)
  assert.equal(s.value().primary,null)
})
test('pane scrolling updates the current visit without adding history',()=>{
  const context=createSelectionContext({project:'P',profile:'F',revisionId:'S'})
  const history=createSelectionHistory(context)
  context.select('Requirement','REQ-A')
  history.visit()
  context.paneView('rtl',{scrollTop:100})
  assert.equal(history.visit(),false)
  assert.equal(history.back(),false)
})

test('comparison restoration validates and projects both endpoints',()=>{
  const context=createSelectionContext({project:'P',profile:'F',revisionId:'S'})
  const endpoint={snapshotId:'S',profileId:'F',instanceId:'top',domain:'clk'}
  context.compare(endpoint,endpoint)
  const saved=context.checkpoint()
  saved.comparison.left.extra='untrusted'
  assert.equal(context.restore(saved),true)
  assert.equal(context.value().comparison.left.extra,undefined)
  saved.comparison.right.domain=' '
  assert.equal(context.restore(saved),false)
  assert.throws(()=>context.compare(endpoint,{...endpoint,domain:'x'.repeat(257)}))
})

test('a completed save cannot discard a newer draft for the same scenario',()=>{
  const store=createWorkflowDraftStore(null,{project:'P',profile:'F',snapshot:'S'})
  const first={version:1,state:'IN_PROGRESS',note:'first',refs:[]}
  store.set('SC-01',first)
  const pending=store.get('SC-01')
  store.set('SC-01',{...first,note:'newer'})
  assert.equal(store.delete('SC-01',pending),false)
  assert.equal(store.get('SC-01').note,'newer')
  assert.equal(store.delete('SC-01',store.get('SC-01')),true)
})
