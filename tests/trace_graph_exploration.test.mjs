import assert from 'node:assert/strict'
import {exploreTraceGraph,prepareTraceGraph,highlightIndirect,tableView} from '../viewer/features/trace-graph/trace-graph.mjs'
import {nodeKey,createTraceGraph} from '../viewer/features/trace-graph/trace-graph.mjs'

assert.equal(nodeKey({entityRef:{id:'REQ',fieldId:'f'}}),'REQ#f')
assert.equal(nodeKey({entityRef:'REQ',fieldRef:'f'}),'REQ#f')
assert.equal(nodeKey({entityRef:{id:'REQ',fieldId:'f'},fieldRef:'f'}),'REQ#f')
assert.equal(nodeKey({entityRef:{id:'REQ',fieldId:'f'},fieldRef:'g'}),null)
{
  const edges=[['a','b'],['b','c'],['c','a'],['c','d']].map(([from,to],i)=>({traceId:String(i),from,to}))
  assert.deepEqual(tableView({nodes:[],edges}).edgeRows.map(e=>e.cycle),[true,true,true,false])
  let current={snapshotId:'s',profileId:'p'}, finish
  const g=createTraceGraph({...current,host:{current:()=>current,neighbors:()=>new Promise(r=>{finish=r}),sourcesFor:()=>[]}})
  g.merge({...current,nodes:[{entityRef:'a',kind:'spec'}],edges:[],remaining:{nodes:0,edges:0}})
  assert.equal(g.partial,null)
  const pending=g.expand('a');current={snapshotId:'new',profileId:'p'}
  finish({snapshotId:'s',profileId:'p',nodes:[{entityRef:'b'}],edges:[]})
  assert.equal((await pending).state,'stale');assert.equal(g.nodes.size,1)
}
{
  let current={snapshotId:'s',profileId:'p'}, reject
  const g=createTraceGraph({...current,host:{current:()=>current,
    neighbors:()=>new Promise((_,r)=>{reject=r}),sourcesFor:()=>[]}})
  g.merge({...current,nodes:[{entityRef:'a',kind:'spec'}],edges:[]})
  const pending=g.expand('a');current={snapshotId:'s',profileId:'new'}
  reject(Error('old profile request cancelled'))
  assert.equal((await pending).state,'stale');assert.equal(g.nodes.size,1)
}

const n=(entityRef,kind,label=entityRef)=>({entityRef,kind,label,quality:'ok'})
const e=(traceId,from,to,extra={})=>({traceId,from,to,relation:'implemented_by',role:'r',reviewState:'approved',resolutionState:'resolved',direct:true,...extra})
const graph={snapshotId:'S1',profileId:'P1',
  nodes:[n('REQ','requirement'),n('RTL1','rtl'),n('VP','verification'),n('EV','evidence'),n('CHK','verification')],
  edges:[e('T1','REQ','RTL1'),e('T2','RTL1','REQ'),e('T3','REQ','VP'),e('T4','VP','EV',{direct:false}),e('T5','REQ','REQ')]}
const q=(x={})=>({snapshotId:'S1',profileId:'P1',rootRefs:['REQ'],direction:'both',...x})

// A completed expansion must not clear another node's outstanding pages or
// hide nodes rejected by the graph-wide budget.
{
  const scope={snapshotId:'S1',profileId:'P1'}
  const g=createTraceGraph({...scope,nodeBudget:2,host:{neighbors:async ref=>
    ({...scope,nodes:[],edges:[],remaining:ref==='A'?4:0}),sourcesFor:()=>[]}})
  g.merge({...scope,nodes:[n('A','rtl'),n('B','rtl'),n('C','rtl')],edges:[]})
  assert.equal(g.partial.remaining,1)
  await g.expand('A');assert.equal(g.partial.remaining,5)
  await g.expand('B');assert.equal(g.partial.remaining,5)
}

{
  const source=structuredClone(graph), prepared=prepareTraceGraph(source)
  const expected=exploreTraceGraph(source,q({maxDepth:2}))
  source.edges.length=0
  const result=exploreTraceGraph(prepared,q({maxDepth:2}))
  assert.deepEqual(result,expected)
  result.edges[0].relation='changed'
  assert.deepEqual(exploreTraceGraph(prepared,q({maxDepth:2})),expected)
  assert.equal(exploreTraceGraph(prepared,q({snapshotId:'old'})).state,'stale')
}

let r=exploreTraceGraph(graph,q())
assert.deepEqual(r.edges.map(x=>x.traceId),['T1','T2','T3','T5'])
assert.deepEqual(r.nodes.map(x=>x.key),['REQ','RTL1','VP'])
assert.equal(r.state,'ready')
assert.equal(r.maxDepth,1);assert.equal(r.nodeBudget,100)
r=exploreTraceGraph(graph,q({maxDepth:2}))
assert.deepEqual(r.nodes.map(x=>x.lane),['spec','rtl','verification','evidence'])
assert.equal(new Set(r.nodes.map(x=>x.key)).size,r.nodes.length)
r=exploreTraceGraph(graph,q({nodeBudget:2}))
assert.equal(r.state,'partial');assert.equal(r.nodes.length,2)
assert.equal(r.remaining.nodes,1);assert.ok(r.remaining.edges>=1)
assert.deepEqual(exploreTraceGraph(graph,q({direction:'in'})).edges.map(x=>x.traceId),['T2','T5'])
assert.deepEqual(exploreTraceGraph(graph,q({reviewStates:['stale']})).nodes.map(x=>x.key),['REQ'])
r=exploreTraceGraph({...graph,nodes:[]},q())
assert.ok(r.nodes.every(x=>x.lane==='unknown'&&x.quality==='unknown'))
assert.equal(exploreTraceGraph(graph,q({snapshotId:'S0'})).state,'stale')
assert.equal(exploreTraceGraph(graph,q({profileId:'P0'})).reason,'profile_mismatch')
assert.equal(exploreTraceGraph(graph,q({direction:undefined})).reason,'direction_required')
assert.equal(exploreTraceGraph(graph,q({rootRefs:[]})).reason,'root_required')
assert.equal(exploreTraceGraph(graph,q({nodeBudget:0})).reason,'invalid_limit')
const shuffled={...graph,nodes:[...graph.nodes].reverse(),edges:[...graph.edges].reverse()}
assert.deepEqual(exploreTraceGraph(shuffled,q({maxDepth:2})),exploreTraceGraph(graph,q({maxDepth:2})))
r=exploreTraceGraph(graph,q({maxDepth:2}))
assert.equal(highlightIndirect(r,null).size,0)
assert.deepEqual([...highlightIndirect(r,{node:'EV'})],['T4'])
assert.deepEqual([...highlightIndirect(r,{node:'REQ'})],[])
const t=tableView(r)
assert.equal(t.edgeRows.length,r.edges.length);assert.equal(t.nodeRows.length,r.nodes.length)
assert.equal(t.edgeRows.find(x=>x.traceId==='T4').directness,'indirect')
assert.ok(t.edgeRows.find(x=>x.traceId==='T1').cycle&&t.edgeRows.find(x=>x.traceId==='T5').cycle)
assert.equal(tableView(exploreTraceGraph({...graph,edges:[e('X','REQ','VP',{direct:undefined})]},q())).edgeRows[0].directness,'unknown')
// EXT-147 bounds: cycle and large fan-out fixtures
const ring=Array.from({length:50},(_,i)=>e('C'+String(i).padStart(2,'0'),'N'+i,'N'+((i+1)%50)))
const rg={snapshotId:'S1',profileId:'P1',nodes:[],edges:ring}
const rq={snapshotId:'S1',profileId:'P1',rootRefs:['N0'],direction:'out'}
r=exploreTraceGraph(rg,{...rq,maxDepth:100})
assert.equal(r.nodes.length,50);assert.equal(r.edges.length,50);assert.equal(r.state,'ready');assert.equal(r.depthLimited,false)
r=exploreTraceGraph(rg,{...rq,maxDepth:5})
assert.equal(r.nodes.length,6);assert.equal(r.depthLimited,true);assert.deepEqual(r.stopReasons,[])
const hub=Array.from({length:500},(_,i)=>e('F'+String(i).padStart(4,'0'),'H','L'+i))
const hg={snapshotId:'S1',profileId:'P1',nodes:[],edges:hub}
const hq={snapshotId:'S1',profileId:'P1',rootRefs:['H'],direction:'out'}
r=exploreTraceGraph(hg,hq)
assert.equal(r.nodes.length,100);assert.equal(r.state,'partial');assert.deepEqual(r.stopReasons,['node_budget'])
assert.equal(r.edges.length,99);assert.equal(r.remaining.nodes,401)
assert.deepEqual(r.edges.map(x=>x.traceId),hub.slice(0,99).map(x=>x.traceId))
assert.deepEqual(exploreTraceGraph({...hg,edges:[...hub].reverse()},hq),r)
r=exploreTraceGraph(hg,{...hq,edgeBudget:10})
assert.equal(r.state,'partial');assert.deepEqual(r.stopReasons,['edge_budget'])
assert.equal(r.edges.length,10);assert.equal(r.scannedEdges,10);assert.equal(r.remaining.edges,490)
assert.deepEqual(r.edges.map(x=>x.traceId),hub.slice(0,10).map(x=>x.traceId))
assert.equal(exploreTraceGraph(hg,{...hq,edgeBudget:0}).reason,'invalid_limit')
assert.equal(exploreTraceGraph(hg,{...hq,edgeBudget:500,nodeBudget:1000}).state,'ready')
// Rejected edges consume traversal budget too, so a selective filter cannot
// force an unbounded scan of a high-fan-out adjacency.
r=exploreTraceGraph(prepareTraceGraph(hg),{...hq,edgeBudget:10,relationKinds:['absent']})
assert.equal(r.state,'partial');assert.equal(r.scannedEdges,10)
assert.equal(r.edges.length,0);assert.equal(r.remainingExact,false)
assert.deepEqual(r.stopReasons,['edge_budget'])
assert.deepEqual(exploreTraceGraph({...hg,edges:[...hub].reverse()},
  {...hq,edgeBudget:10,relationKinds:['absent']}),r)
// A self-loop appears in both adjacency indexes but costs one edge scan.
r=exploreTraceGraph(graph,q({edgeBudget:5,maxDepth:2}))
assert.equal(r.scannedEdges,5);assert.equal(r.state,'ready')
// docs/71 §6.2: the lane layout must not be applied to the schematic (diagram) view
import {readFileSync} from 'node:fs'
import {laneOf,layoutLanes,LANES} from '../viewer/features/trace-graph/trace-graph.mjs'
const src=p=>readFileSync(new URL('../viewer/'+p,import.meta.url),'utf8')
const diagramSrc=src('features/spec-rtl/diagram.js'),graphSrc=src('features/trace-graph/trace-graph.mjs')
assert.ok(!/trace-graph|layoutLanes|exploreTraceGraph|laneOf/.test(diagramSrc))
assert.ok(!/diagram|schematic|svg|document\.|viewBox/i.test(graphSrc.replace(/\/\/.*$/gm,'')))
assert.ok(!LANES.includes('diagram')&&!LANES.includes('schematic'))
assert.equal(laneOf('diagram'),'unknown');assert.equal(laneOf('schematic'),'unknown')
const frozen=JSON.stringify(graph)
exploreTraceGraph(graph,q({maxDepth:2}));layoutLanes([{key:'a',lane:'rtl',label:'a'}])
assert.equal(JSON.stringify(graph),frozen)
console.log('trace graph exploration ok')
