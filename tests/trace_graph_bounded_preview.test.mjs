import assert from 'node:assert/strict'
import {prepareBoundedGraph, exploreBoundedGraph} from '../tools/trace_graph_bounded_preview.mjs'
import {exploreTraceGraph} from '../viewer/features/trace-graph/trace-graph.mjs'

const node = entityRef => ({entityRef, kind:'rtl', quality:'ok'})
const edge = (traceId, from, to) => ({traceId, from, to, relation:'data', reviewState:'approved'})
const ring = Array.from({length:100}, (_,i) => edge('C'+String(i).padStart(3,'0'), 'N'+i, 'N'+((i+1)%100)))
const fan = Array.from({length:3000}, (_,i) => edge('F'+String(i).padStart(4,'0'), 'H', 'L'+i))
const graph = {snapshotId:'S', profileId:'P', inventoryComplete:true,
  nodes:[...Array.from({length:100}, (_,i)=>node('N'+i)), node('H'),
    ...Array.from({length:3000}, (_,i)=>node('L'+i))], edges:[...ring,...fan]}
const handle = prepareBoundedGraph(graph)
const query = (extra={}) => ({...handle, rootRefs:['N0'], direction:'out',
  maxDepth:101, nodeBudget:200, edgeBudget:400, ...extra})
const run = extra => exploreBoundedGraph(handle, query(extra))

const cycle = run()
assert.equal(cycle.state, 'ready')
assert.equal(cycle.edges.length, 100)
assert.equal(cycle.totalEdges, 100)
assert.deepEqual(cycle.edges, exploreTraceGraph(graph, query()).edges)
const depth = run({maxDepth:1})
assert.equal(depth.state, 'partial')
assert.equal(depth.depthScopeComplete, true)
assert.equal(depth.edgesWithinDepth, 1)
assert.equal(depth.totalEdges, null)
assert.ok(depth.stopReasons.includes('depth_boundary'))
assert.equal(run({maxDepth:0}).totalEdges, null)
const hub = run({rootRefs:['H'], maxDepth:1, edgeBudget:10})
assert.equal(hub.state, 'partial')
assert.equal(hub.totalEdges, null)
assert.equal(hub.scannedEdges, 10)
assert.deepEqual(hub.stopReasons, ['edge_budget'])
assert.deepEqual(hub.edges.map(e=>e.traceId), fan.slice(0,10).map(e=>e.traceId))
const filtered = run({rootRefs:['H'], maxDepth:1, edgeBudget:10, relationKinds:['missing']})
assert.equal(filtered.state, 'partial')
assert.equal(filtered.scannedEdges, 10)
assert.equal(filtered.edges.length, 0)
assert.equal(filtered.totalEdges, null)
assert.ok(run({rootRefs:['H'], maxDepth:1, nodeBudget:3, edgeBudget:4000}).stopReasons.includes('node_budget'))

const reversed = prepareBoundedGraph({...graph, nodes:[...graph.nodes].reverse(), edges:[...graph.edges].reverse()})
assert.equal(reversed.graphDigest, handle.graphDigest)
assert.deepEqual(exploreBoundedGraph(reversed, query()), cycle)
assert.equal(run({graphDigest:'old'}).state, 'stale')
assert.equal(run({snapshotId:'old'}).state, 'stale')
assert.equal(run({profileId:'old'}).state, 'stale')
assert.equal(run({edgeBudget:Infinity}).state, 'error')
assert.equal(run({nodeBudget:0}).state, 'error')
assert.throws(()=>prepareBoundedGraph({...graph, edges:[...graph.edges, graph.edges[0]]}), /duplicate/)

const incomplete = prepareBoundedGraph({...graph, inventoryComplete:false})
const partial = exploreBoundedGraph(incomplete, {...query(), ...incomplete})
assert.equal(partial.state, 'partial')
assert.equal(partial.totalEdges, null)
assert.ok(partial.stopReasons.includes('inventory_incomplete'))
const missing = prepareBoundedGraph({...graph, nodes:graph.nodes.filter(n=>n.entityRef!=='N1')})
assert.ok(exploreBoundedGraph(missing, {...query(), ...missing}).stopReasons.includes('unresolved_node'))

graph.edges.length = 0
cycle.edges[0].relation = 'changed'
assert.equal(run().edges[0].relation, 'data')
assert.equal(run().edges.length, 100)
console.log('EXT-147 bounded preview checks passed')
