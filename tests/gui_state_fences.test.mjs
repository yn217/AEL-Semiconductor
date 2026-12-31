import test from 'node:test'
import assert from 'node:assert/strict'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'
import {createPrefetchQueue} from '../viewer/rendering/performance-scale.mjs'

test('query cache binds explicit target revision, instance and canonical analysis',()=>{
  const context=createSelectionContext({project:'P',snapshotId:'S',profile:'F'})
  const options={target:'A',targetKind:'RTLAnchor',targetRevision:'v1',targetScope:{instance:'u'},
    analysis:{version:'1',mode:'trace'},scope:'read'}
  const first=context.begin('trace',options);context.finish(first,'ok',{value:1})
  const same=context.begin('trace',{...options,analysis:{mode:'trace',version:'1'}})
  assert.equal(same.key,first.key)
  assert.deepEqual(context.view('trace').data,{value:1})
  const other=context.begin('trace',{...options,targetRevision:'v2'})
  assert.notEqual(other.key,first.key)
  assert.equal(context.view('trace').data,undefined)
  const instance=context.begin('trace',{...options,targetScope:{instance:'v'}})
  assert.notEqual(instance.key,first.key)
  assert.throws(()=>context.begin('trace',{...options,targetRevision:42}),/Invalid query target identity/)
})

test('pane changes fence only their own requests including A-B-A',()=>{
  const s=createSelectionContext({project:'P',revisionId:'S',profile:'F'})
  s.pane('rtl','Artifact','A')
  const rtl=s.begin('rtl-fetch',{pane:'rtl',scope:'read'})
  const spec=s.begin('spec-fetch',{pane:'spec',scope:'read'})
  s.pane('rtl','Artifact','A')
  assert.equal(s.accepts(rtl),true)
  s.pane('rtl','Artifact','B'); s.pane('rtl','Artifact','A')
  assert.equal(rtl.signal.aborted,true)
  assert.equal(s.finish(rtl,'ok','stale'),false)
  assert.equal(s.view('rtl-fetch'),null)
  assert.equal(s.finish(spec,'ok','spec'),true)
  assert.throws(()=>s.begin('spec-fetch',{pane:'invalid'}),/Invalid query pane/)
})

test('prefetch releases queue budget and rejects malformed jobs',()=>{
  const q=createPrefetchQueue({byteBudget:10,maxJobs:2})
  assert.equal(q.enqueue({generation:0,bytes:-1}),false)
  assert.equal(q.enqueue({generation:0,bytes:NaN}),false)
  assert.equal(q.enqueue({generation:0,bytes:10}),true)
  assert.equal(q.next({foregroundBusy:true}),null)
  assert.equal(q.queuedBytes,10)
  assert.equal(q.next().bytes,10)
  assert.equal(q.queuedBytes,0)
  assert.equal(q.enqueue({generation:0,bytes:10}),true)
  q.bumpGeneration()
  assert.equal(q.queuedBytes,0)
  assert.equal(q.enqueue({generation:0,bytes:1}),false)
})


test('selection scopes and pane anchors cannot mutate after publication',()=>{
  const context=createSelectionContext({project:'P',revisionId:'S',profile:'F'})
  const scope={instance:{path:['top','fifo']}}
  const anchor={startLine:1,startColumn:1,endLine:2,endColumn:3,extra:{labels:['a']}}
  context.select('Requirement','REQ-A',{scope})
  context.pane('rtl','Artifact','RTL-A',anchor,{scope})
  const ticket=context.begin('rtl',{pane:'rtl'})
  scope.instance.path[1]='changed';anchor.extra.labels[0]='changed'
  const state=context.value()
  assert.deepEqual(state.primary.scope.instance.path,['top','fifo'])
  assert.deepEqual(state.panes.rtl.anchor.extra.labels,['a'])
  assert.throws(()=>{state.panes.rtl.anchor.extra.labels[0]='changed'},TypeError)
  const cyclic={};cyclic.self=cyclic
  context.pane('rtl','Artifact','RTL-B',cyclic)
  assert.equal(context.value().panes.rtl.id,'RTL-A')
  assert.equal(context.accepts(ticket),true)
})


test('related selections survive history and clear on a new primary or revocation',()=>{
  const context=createSelectionContext({project:'P',revisionId:'S',profile:'F'})
  context.select('Requirement','REQ-A')
  const scope={ownerId:'REQ-A'}
  context.setRelated([{kind:'Trace',id:'TR-A',scope},{kind:'Trace',id:'TR-B',scope}])
  const saved=context.checkpoint(), ticket=context.begin('old')
  context.setRelated([{kind:'Trace',id:'TR-B',scope}])
  assert.equal(context.accepts(ticket),false)
  assert.equal(context.restore(saved),true)
  assert.deepEqual(context.value().related.map(x=>x.id),['TR-A','TR-B'])
  context.setRelated([{kind:'Trace',id:'TR-A'},{kind:'Trace',id:'TR-A'}])
  assert.equal(context.value().related.length,2)
  context.select('Requirement','REQ-B')
  assert.equal(context.value().related.length,0)
  context.revoke()
  context.setRelated([{kind:'Trace',id:'TR-A'}])
  assert.equal(context.value().related.length,0)
})

test('revocation rejects late pane and selection events until authorization returns',()=>{
  const context=createSelectionContext({project:'P',profile:'F',snapshotId:'S'})
  context.select('Requirement','REQ-A')
  context.revoke()
  context.select('Requirement','REQ-B')
  context.pane('rtl','RTLAnchor','RTL-A')
  context.compare({snapshotId:'S',profileId:'F',instanceId:'u',domain:'clk'},
                  {snapshotId:'S2',profileId:'F',instanceId:'u',domain:'clk'})
  assert.equal(context.value().primary,null)
  assert.deepEqual(context.value().panes,{})
  assert.equal(context.value().comparison,null)
  assert.equal(context.canReveal('rtl',true),false)
  context.authorize()
  assert.equal(context.select('Requirement','REQ-C').primary.id,'REQ-C')
})
