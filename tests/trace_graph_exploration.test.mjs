import assert from 'node:assert/strict'
import {exploreTraceGraph,highlightIndirect,tableView} from '../viewer/features/trace-graph/trace-graph.mjs'

const n=(entityRef,kind,label=entityRef)=>({entityRef,kind,label,quality:'ok'})
const e=(traceId,from,to,extra={})=>({traceId,from,to,relation:'implemented_by',role:'r',reviewState:'approved',resolutionState:'resolved',direct:true,...extra})
const graph={snapshotId:'S1',profileId:'P1',
  nodes:[n('REQ','requirement'),n('RTL1','rtl'),n('VP','verification'),n('EV','evidence'),n('CHK','verification')],
  edges:[e('T1','REQ','RTL1'),e('T2','RTL1','REQ'),e('T3','REQ','VP'),e('T4','VP','EV',{direct:false}),e('T5','REQ','REQ')]}
const q=(x={})=>({snapshotId:'S1',profileId:'P1',rootRefs:['REQ'],direction:'both',...x})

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
console.log('trace graph exploration ok')
