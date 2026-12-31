// EXT-147 fixed-snapshot preview using the existing trace graph index and BFS.
import {createHash} from 'node:crypto'
import {nodeKey, prepareTraceGraph, exploreTraceGraph} from '../viewer/features/trace-graph/trace-graph.mjs'

const indexes = new WeakMap()
function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical)
  if (value && typeof value === 'object')
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonical(value[key])]))
  return value
}
const hash = value => createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex')

export function prepareBoundedGraph(graph) {
  if (!graph?.snapshotId || !graph?.profileId || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges))
    throw Error('graph scope and inventory required')
  const nodes = graph.nodes.map(nodeKey), edges = graph.edges.map(e => e?.traceId)
  if (nodes.some(k => typeof k !== 'string' || !k) || new Set(nodes).size !== nodes.length ||
      edges.some(k => typeof k !== 'string' || !k) || new Set(edges).size !== edges.length ||
      graph.edges.some(e => !nodeKey(e.from) || !nodeKey(e.to)))
    throw Error('invalid or duplicate graph identity')
  const sort = (a,b) => a < b ? -1 : a > b ? 1 : 0
  const digest = hash({...graph, nodes:[...graph.nodes].sort((a,b)=>sort(nodeKey(a),nodeKey(b))),
    edges:[...graph.edges].sort((a,b)=>sort(a.traceId,b.traceId))})
  const handle = Object.freeze({snapshotId:graph.snapshotId, profileId:graph.profileId, graphDigest:digest})
  indexes.set(handle, {index:prepareTraceGraph(graph), complete:graph.inventoryComplete === true})
  return handle
}

export function exploreBoundedGraph(handle, query) {
  const prepared = indexes.get(handle)
  if (!prepared || !query) return {state:'error', reason:'missing_index_or_query'}
  for (const field of ['snapshotId','profileId','graphDigest'])
    if (!query[field] || query[field] !== handle[field]) return {state:'stale',reason:field+'_mismatch'}
  // Require finite budgets. Existing BFS also limits its depth-boundary
  // probe by edgeBudget, separately from the traversal scan counter.
  if (!Number.isSafeInteger(query.edgeBudget) || query.edgeBudget < 1 ||
      !Number.isSafeInteger(query.nodeBudget) || query.nodeBudget < 1 ||
      !Number.isSafeInteger(query.maxDepth) || query.maxDepth < 0)
    return {state:'error',reason:'invalid_limit'}
  const result = exploreTraceGraph(prepared.index, query)
  if (result.state === 'error' || result.state === 'stale') return result
  const inventoryComplete = prepared.complete
  const unresolved = result.nodes.some(n => !n.quality || n.quality === 'unknown')
  const scopeComplete = result.state === 'ready' && inventoryComplete && !unresolved
  // Depth-boundary probing can also stop conservatively at its budget.
  // Neither case proves that the reachable graph was exhausted.
  const complete = scopeComplete && !result.depthLimited
  return {...result, state:complete?'ready':'partial', partial:!complete,
    graphDigest:handle.graphDigest, queryDigest:hash(query),
    inventoryComplete, depthScopeComplete:scopeComplete,
    edgesWithinDepth:scopeComplete?result.edges.length:null,
    totalEdges:complete?result.edges.length:null,
    stopReasons:[...result.stopReasons, ...(!inventoryComplete?['inventory_incomplete']:[]),
      ...(unresolved?['unresolved_node']:[]), ...(result.depthLimited?['depth_boundary']:[])],
    traversalScanLimit:query.edgeBudget, depthProbeLimit:query.edgeBudget}
}
