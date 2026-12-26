import test from 'node:test'
import assert from 'node:assert/strict'
import {createSelectionContext} from '../viewer/state/selection-context.mjs'
import {createPrefetchQueue} from '../viewer/rendering/performance-scale.mjs'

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
