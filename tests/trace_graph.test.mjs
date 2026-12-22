import assert from 'node:assert/strict'
import test from 'node:test'
import {createTraceGraph} from '../viewer/features/trace-graph/trace-graph.mjs'

const r=id=>({id}), n=id=>({entityRef:r(id),kind:'x',label:id})
const e=(traceId,a,b,extra={})=>({traceId,from:r(a),to:r(b),relation:'verified_by',reviewState:'candidate',direct:true,...extra})
function make(over={}){
  const calls={compare:[],review:[]}
  const host={
    sourcesFor:ref=>ref.id==='NOSRC'?[]:[ref.id+'@src'],
    compare:(a,b)=>calls.compare.push([a.id,b.id]),
    openReviewDrawer:x=>calls.review.push(x.traceId),
    neighbors:async()=>({snapshotId:'S1',profileId:'P',nodes:[n('B'),n('C')],edges:[e('t1','A','B'),e('t2','B','A'),e('t3','B','C',{direct:false})]}),
    ...over}
  const g=createTraceGraph({snapshotId:'S1',profileId:'P',host,nodeBudget:3})
  g.merge({snapshotId:'S1',profileId:'P',nodes:[n('A'),n('NOSRC')],edges:[]})
  return {g,calls}
}

test('node selection returns sources; unresolved is unknown',()=>{
  const {g}=make()
  assert.deepEqual(g.selectNode('A').sources,['A@src'])
  assert.equal(g.selectNode('NOSRC').state,'unknown')
  assert.equal(g.selectNode('ZZ').ok,false)
})
test('expand adds neighbors, keeps cycle edge, no duplicates, respects budget',async()=>{
  const {g}=make()
  const res=await g.expand('A')
  assert.equal(res.state,'partial')
  assert.equal(g.nodes.size,3)
  assert.ok(g.edges.has('t1')&&g.edges.has('t2'))
  assert.equal(g.edges.has('t3'),false)
  assert.equal((await g.expand('A')).unchanged,true)
})
test('edge selection compares both ends; no edge is unknown',async()=>{
  const {g,calls}=make();await g.expand('A')
  assert.equal(g.selectEdge('t1').ok,true)
  assert.deepEqual(calls.compare,[['A','B']])
  assert.equal(g.selectEdge('nope').state,'unknown')
})
test('filter/collapse keep selection and state it is hidden',async()=>{
  const {g}=make();await g.expand('A');g.selectEdge('t1')
  const f=g.setFilter({relationKinds:new Set(['other'])})
  assert.equal(f.selectionHidden,true)
  assert.deepEqual(g.selection,{kind:'edge',id:'t1'})
  assert.equal(g.setFilter({relationKinds:null}).selectionHidden,false)
  g.selectNode('A')
  assert.equal(g.toggleCollapse('A').selectionHidden,true)
})
test('back restores expansion, pan/zoom; rejects other version',async()=>{
  const {g}=make();await g.expand('A');g.setView({panX:5,zoom:2});g.selectNode('A');g.leave()
  g.setView({panX:0,zoom:1})
  const b=g.back()
  assert.deepEqual(b.view,{panX:5,panY:0,zoom:2})
  assert.deepEqual(g.expandedIds(),['A'])
  g.leave()
  assert.equal(g.back({snapshotId:'S2',profileId:'P'}).state,'stale')
})
test('stale response rejected; failed expand is retryable',async()=>{
  const {g}=make({neighbors:async()=>({snapshotId:'OLD',profileId:'P',nodes:[n('Z')],edges:[]})})
  assert.equal((await g.expand('A')).state,'stale');assert.equal(g.nodes.has('Z'),false)
  const {g:h}=make({neighbors:async()=>{throw Error('x')}})
  assert.deepEqual(await h.expand('A'),{ok:false,state:'error',retry:true})
})
test('approval is delegated and never changes review state',async()=>{
  const {g,calls}=make();await g.expand('A')
  const res=g.requestApproval('t1')
  assert.deepEqual(calls.review,['t1']);assert.equal(res.reviewState,'candidate')
  assert.equal(g.edges.get('t1').reviewState,'candidate')
})
