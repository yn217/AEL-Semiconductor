import test from 'node:test'
import assert from 'node:assert/strict'
import {loadTraceNeighbors,indexedTracePage} from '../viewer/features/trace-graph/trace-neighbors.mjs'

test('indexed pages preserve opaque cursors and reject mismatched scope',async()=>{
  let path
  const page=await indexedTracePage({ref:{id:'REQ',fieldId:'F'},snapshotId:'S',profileId:'P',cursor:'signed.token',
    get:async p=>{path=p;return {snapshotId:'S',profileId:'P',nextCursor:'next.token',
      data:{snapshotId:'S',profileId:'P',remainingCandidates:2,nodes:[],edges:[]}}}})
  assert.match(path,/cursor=signed.token/);assert.match(path,/field=F/)
  assert.equal(page.nextCursor,'next.token');assert.equal(page.remaining,2)
  await assert.rejects(indexedTracePage({ref:'REQ',snapshotId:'S',profileId:'P',get:async()=>({snapshotId:'old'})}))
})
import {createTraceGraph,laneOf} from '../viewer/features/trace-graph/trace-graph.mjs'

const traces={
  T1:{id:'T1',kind:'Trace',from:{id:'REQ'},to:{id:'VP'},relation:'verified_by',reviewState:'approved'},
  T2:{id:'T2',kind:'Trace',from:{id:'VP',fieldId:'CP'},to:{id:'RTL'},relation:'observed_by',reviewState:'stale',anchors:[{anchorId:'AN'}]}
}
const nodeFor=entityRef=>({entityRef,kind:entityRef.id==='REQ'?'requirement':'rtl',label:entityRef.id})

test('reverse paths use real trace endpoints and only incident edges, preserving fields and stale state',async()=>{
  const sources=[], calls=[]
  const result=await loadTraceNeighbors({ref:{id:'RTL'},kind:'rtl',snapshotId:'S',profileId:'P',nodeFor,
    rememberSource:(id,a)=>sources.push([id,a.id]),get:async path=>{
      calls.push(path)
      if(path.startsWith('reverse-target/'))return {target:'RTL',total:1,items:[{relation:'observed_by',via:'T2/T1'}]}
      if(path==='anchor/AN')return {id:'AN',artifact:'RTL',valid:true,snapshot:{span:{startLine:4}}}
      return traces[path.split('/')[1]]??null
    }})
  assert.deepEqual(result.edges.map(e=>e.traceId),['T2'])
  assert.deepEqual(result.edges[0].from,{id:'VP',fieldId:'CP'})
  assert.equal(result.edges[0].reviewState,'stale')
  assert.deepEqual(result.nodes.map(n=>n.entityRef.id).sort(),['RTL','VP'])
  assert.deepEqual(sources,[['RTL','AN']]);assert.ok(calls.includes('trace/T1'))
  assert.equal(result.nextCursor,null)
})

test('paged expansion resumes without inventing source or coverage traces',async()=>{
  const calls=[]
  const result=await loadTraceNeighbors({ref:{id:'REQ'},kind:'requirement',snapshotId:'S',profileId:'P',nodeFor,
    maxPages:1,rememberSource:()=>{},get:async path=>{
      calls.push(path)
      if(path.startsWith('forward-target/'))return {requirement:'REQ',total:2,items:[{via:'T1'}]}
      return traces[path.split('/')[1]]??null
    }})
  assert.equal(result.nextCursor,1);assert.equal(result.remaining,1)
  assert.deepEqual(result.edges.map(e=>e.traceId),['T1'])
  assert.ok(calls.includes('forward-target/REQ?start=0&size=20'))
  const cursors=[]
  const graph=createTraceGraph({snapshotId:'S',profileId:'P',host:{neighbors:async(ref,{cursor})=>{
    cursors.push(cursor)
    return {snapshotId:'S',profileId:'P',nodes:[],edges:[],remaining:cursor?0:1,nextCursor:cursor?null:1}
  }}})
  graph.merge({snapshotId:'S',profileId:'P',nodes:[nodeFor({id:'REQ'})],edges:[]})
  await graph.expand('REQ');await graph.expand('REQ')
  assert.deepEqual(cursors,[0,1]);assert.equal((await graph.expand('REQ')).unchanged,true)
  assert.equal(laneOf('sva'),'verification');assert.equal(laneOf('EvidenceRun'),'evidence')
})
