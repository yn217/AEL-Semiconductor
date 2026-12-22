// Pure exploration/layout for the relation graph (docs/71 §6.2). No DOM access.
export const DEFAULT_MAX_DEPTH=1
export const DEFAULT_NODE_BUDGET=100
export const LANES=['spec','rtl','verification','evidence']
const KIND_LANE={spec:'spec',requirement:'spec',rtl:'rtl',verification:'verification',
  verificationpattern:'verification',evidence:'evidence'}
const DIRECTIONS=['out','in','both']

export function nodeKey(ref){
  if(typeof ref==='string')return ref
  if(!ref||typeof ref.entityRef!=='string')return null
  return ref.fieldRef?ref.entityRef+'#'+ref.fieldRef:ref.entityRef
}
export function laneOf(kind){return KIND_LANE[String(kind||'').toLowerCase()]||'unknown'}
const byText=(a,b)=>a<b?-1:a>b?1:0

function fail(state,reason){return {state,reason,nodes:[],edges:[],remaining:{nodes:0,edges:0},partial:false}}

// graph: {snapshotId,profileId,nodes:[GraphNode],edges:[GraphEdge]}
// query: TraceGraphQuery (docs/71 §6.1); maxDepth/nodeBudget default to the proposed values.
export function exploreTraceGraph(graph,query){
  if(!graph||!query)return fail('error','missing_input')
  if(query.snapshotId!==undefined&&query.snapshotId!==graph.snapshotId)return fail('stale','snapshot_mismatch')
  if(query.profileId!==undefined&&query.profileId!==graph.profileId)return fail('stale','profile_mismatch')
  if(!DIRECTIONS.includes(query.direction))return fail('error','direction_required')
  const maxDepth=query.maxDepth??DEFAULT_MAX_DEPTH,budget=query.nodeBudget??DEFAULT_NODE_BUDGET
  const edgeBudget=query.edgeBudget??Infinity
  if(!Number.isInteger(maxDepth)||maxDepth<0||!Number.isInteger(budget)||budget<1)return fail('error','invalid_limit')
  if(edgeBudget!==Infinity&&(!Number.isInteger(edgeBudget)||edgeBudget<1))return fail('error','invalid_limit')
  const roots=(query.rootRefs||[]).map(nodeKey)
  if(!roots.length||roots.includes(null))return fail('error','root_required')

  const known=new Map()
  for(const n of graph.nodes||[]){const k=nodeKey(n);if(k!==null&&!known.has(k))known.set(k,n)}
  const kinds=query.relationKinds?new Set(query.relationKinds):null
  const states=query.reviewStates?new Set(query.reviewStates):null
  const adjacent=new Map()
  const add=(k,e)=>{if(!adjacent.has(k))adjacent.set(k,[]);adjacent.get(k).push(e)}
  for(const e of [...(graph.edges||[])].sort((a,b)=>byText(String(a.traceId),String(b.traceId)))){
    if(kinds&&!kinds.has(e.relation))continue
    if(states&&!states.has(e.reviewState))continue
    const f=nodeKey(e.from),t=nodeKey(e.to)
    if(f===null||t===null)continue
    if(query.direction!=='in')add(f,e)
    if(query.direction!=='out')add(t,e)
  }

  const visited=new Set(),edges=new Map(),order=[]
  const omittedNodes=new Set(),omittedEdges=new Set()
  const take=k=>{if(visited.has(k))return true;if(visited.size>=budget)return false;visited.add(k);order.push(k);return true}
  let frontier=[]
  for(const r of [...new Set(roots)].sort(byText)){if(take(r))frontier.push(r);else omittedNodes.add(r)}
  let scanned=0,edgeLimited=false,depthLimited=false
  for(let depth=0;depth<maxDepth&&frontier.length;depth++){
    const next=[]
    for(const k of frontier)for(const e of adjacent.get(k)||[]){
      if(edges.has(e.traceId))continue
      if(scanned>=edgeBudget){edgeLimited=true;omittedEdges.add(e.traceId);continue}
      scanned++
      const other=nodeKey(e.from)===k?nodeKey(e.to):nodeKey(e.from)
      const wasVisited=visited.has(other)
      if(!take(other)){omittedNodes.add(other);omittedEdges.add(e.traceId);continue}
      edges.set(e.traceId,e)
      if(!wasVisited)next.push(other)
    }
    frontier=next
  }
  for(const k of frontier){if((adjacent.get(k)||[]).some(e=>!edges.has(e.traceId))){depthLimited=true;break}}
  for(const k of [...omittedNodes])if(visited.has(k))omittedNodes.delete(k)
  for(const id of [...omittedEdges])if(edges.has(id))omittedEdges.delete(id)

  const nodes=order.map(k=>{
    const n=known.get(k)
    return n?{key:k,...n,lane:laneOf(n.kind)}:{key:k,entityRef:k,kind:'unknown',label:k,quality:'unknown',lane:'unknown'}
  })
  const partial=omittedNodes.size>0||omittedEdges.size>0
  const stopReasons=[...(omittedNodes.size?['node_budget']:[]),...(edgeLimited?['edge_budget']:[])]
  return {state:partial?'partial':'ready',nodes:layoutLanes(nodes),
    edges:[...edges.values()].sort((a,b)=>byText(String(a.traceId),String(b.traceId))),
    partial,remaining:{nodes:omittedNodes.size,edges:omittedEdges.size},nodeBudget:budget,maxDepth,
    edgeBudget:edgeBudget===Infinity?null:edgeBudget,scannedEdges:scanned,stopReasons,depthLimited}
}

export function layoutLanes(nodes){
  const rank=l=>{const i=LANES.indexOf(l);return i<0?LANES.length:i}
  const sorted=[...nodes].sort((a,b)=>rank(a.lane)-rank(b.lane)||byText(String(a.label??''),String(b.label??''))||byText(a.key,b.key))
  const counts={}
  return sorted.map(n=>({...n,laneIndex:counts[n.lane]=(counts[n.lane]??-1)+1}))
}

// Indirect edges are emphasised only for the selected node/edge; direct is never inferred.
export function highlightIndirect(result,selection){
  if(!selection)return new Set()
  const out=new Set()
  for(const e of result.edges){
    if(e.direct!==false)continue
    if(selection.traceId===e.traceId||(selection.node&&[nodeKey(e.from),nodeKey(e.to)].includes(selection.node)))out.add(e.traceId)
  }
  return out
}

export function tableView(result){
  const directness=e=>e.direct===true?'direct':e.direct===false?'indirect':'unknown'
  return {
    state:result.state,partial:result.partial,remaining:result.remaining,
    nodeRows:result.nodes.map(n=>({key:n.key,lane:n.lane,kind:n.kind,label:n.label,quality:n.quality??'unknown'})),
    edgeRows:result.edges.map(e=>({traceId:e.traceId,from:nodeKey(e.from),to:nodeKey(e.to),relation:e.relation,
      role:e.role??'unknown',reviewState:e.reviewState??'unknown',resolutionState:e.resolutionState??'unknown',
      directness:directness(e),cycle:isCycleEdge(result,e)}))
  }
}

function isCycleEdge(result,e){
  const f=nodeKey(e.from),t=nodeKey(e.to)
  if(f===t)return true
  return result.edges.some(o=>o!==e&&nodeKey(o.from)===t&&nodeKey(o.to)===f)
}
