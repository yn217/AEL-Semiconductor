// Pure exploration/layout for the relation graph (docs/71 §6.2). No DOM access.
export const DEFAULT_MAX_DEPTH=1
export const DEFAULT_NODE_BUDGET=100
export const LANES=['spec','rtl','verification','evidence']
const KIND_LANE={spec:'spec',requirement:'spec',rtl:'rtl',verification:'verification',
  verificationpattern:'verification',pattern:'verification',sva:'verification',checker:'verification',
  test:'verification',uvm:'verification',coverage:'evidence',log:'evidence',evidence:'evidence',
  evidencerun:'evidence'}
const DIRECTIONS=['out','in','both']

export function nodeKey(ref){
  if(typeof ref==='string')return ref||null
  if(!ref||typeof ref!=='object')return null
  const base=typeof ref.entityRef==='object'?nodeKey(ref.entityRef):(ref.entityRef||ref.id)
  if(typeof base!=='string'||!base)return null
  const field=ref.fieldRef||ref.fieldId
  // A GraphNode may repeat the field already present in its entityRef.
  // Conflicting field identities cannot safely resolve to either endpoint.
  if(typeof ref.entityRef==='object'&&ref.entityRef&&field){
    const inner=ref.entityRef.fieldRef||ref.entityRef.fieldId
    if(inner)return inner===field?base:null
  }
  return field?base+'#'+field:base
}
export function laneOf(kind){return KIND_LANE[String(kind||'').toLowerCase()]||'unknown'}
const byText=(a,b)=>a<b?-1:a>b?1:0

function fail(state,reason){return {state,reason,nodes:[],edges:[],remaining:{nodes:0,edges:0},partial:false}}

// graph: {snapshotId,profileId,nodes:[GraphNode],edges:[GraphEdge]}
// query: TraceGraphQuery (docs/71 §6.1); maxDepth/nodeBudget default to the proposed values.
const preparedGraphs=new WeakMap()
function buildIndex(graph){
  const known=new Map(),out=new Map(),incoming=new Map()
  for(const n of graph.nodes||[]){const k=nodeKey(n);if(k!==null&&!known.has(k))known.set(k,n)}
  const add=(map,k,e)=>{if(!map.has(k))map.set(k,[]);map.get(k).push(e)}
  for(const e of [...(graph.edges||[])].sort((a,b)=>byText(String(a.traceId),String(b.traceId)))){
    const f=nodeKey(e.from),t=nodeKey(e.to)
    if(f!==null&&t!==null){add(out,f,e);add(incoming,t,e)}
  }
  return {known,out,incoming}
}
// Explicit immutable snapshot boundary. Rebuild when the source graph changes.
export function prepareTraceGraph(graph){
  const snapshot=structuredClone(graph)
  const handle=Object.freeze({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId})
  preparedGraphs.set(handle,buildIndex(snapshot))
  return handle
}
export function exploreTraceGraph(graph,query){
  if(!graph||!query)return fail('error','missing_input')
  if(query.snapshotId!==undefined&&query.snapshotId!==graph.snapshotId)return fail('stale','snapshot_mismatch')
  if(query.profileId!==undefined&&query.profileId!==graph.profileId)return fail('stale','profile_mismatch')
  if(!DIRECTIONS.includes(query.direction))return fail('error','direction_required')
  const maxDepth=query.maxDepth??DEFAULT_MAX_DEPTH,budget=query.nodeBudget??DEFAULT_NODE_BUDGET
  const edgeBudget=query.edgeBudget??Math.min(100000,Math.max(1000,budget*64))
  if(!Number.isSafeInteger(maxDepth)||maxDepth<0||!Number.isSafeInteger(budget)||budget<1)return fail('error','invalid_limit')
  if(!Number.isSafeInteger(edgeBudget)||edgeBudget<1)return fail('error','invalid_limit')
  const roots=(query.rootRefs||[]).map(nodeKey)
  if(!roots.length||roots.includes(null))return fail('error','root_required')

  const {known,out,incoming}=preparedGraphs.get(graph)||buildIndex(graph)
  const kinds=query.relationKinds?new Set(query.relationKinds):null
  const states=query.reviewStates?new Set(query.reviewStates):null
  // Merge the immutable adjacency indexes lazily. A budgeted query must not
  // materialize or filter an entire high-fan-out adjacency list first.
  function* neighbors(k){
    const outgoing=query.direction==='in'?[]:out.get(k)||[]
    const entering=query.direction==='out'?[]:incoming.get(k)||[]
    let oi=0,ii=0
    while(oi<outgoing.length||ii<entering.length){
      let edge
      if(ii===entering.length||(oi<outgoing.length&&
        byText(String(outgoing[oi].traceId),String(entering[ii].traceId))<=0))edge=outgoing[oi++]
      else edge=entering[ii++]
      yield {edge,remaining:outgoing.length-oi+entering.length-ii}
    }
  }
  const matches=e=>(!kinds||kinds.has(e.relation))&&(!states||states.has(e.reviewState))

  const visited=new Set(),edges=new Map(),order=[]
  const omittedNodes=new Set(),omittedEdges=new Set()
  const take=k=>{if(visited.has(k))return true;if(visited.size>=budget)return false;visited.add(k);order.push(k);return true}
  let frontier=[]
  for(const r of [...new Set(roots)].sort(byText)){if(take(r))frontier.push(r);else omittedNodes.add(r)}
  let scanned=0,edgeLimited=false,depthLimited=false,unscanned=0,remainingExact=true
  const scannedIds=new Set()
  traversal: for(let depth=0;depth<maxDepth&&frontier.length;depth++){
    const next=[]
    for(const k of frontier)for(const {edge:e,remaining} of neighbors(k)){
      if(scannedIds.has(e.traceId))continue
      if(scanned>=edgeBudget){
        edgeLimited=true
        // Exact for a single unfiltered one-direction adjacency at the
        // final depth. Otherwise report the known pending edge only.
        remainingExact=!kinds&&!states&&query.direction!=='both'&&frontier.length===1&&depth===maxDepth-1
        unscanned=remainingExact?remaining+1:1
        break traversal
      }
      scanned++;scannedIds.add(e.traceId)
      if(!matches(e))continue
      const other=nodeKey(e.from)===k?nodeKey(e.to):nodeKey(e.from)
      const wasVisited=visited.has(other)
      if(!take(other)){omittedNodes.add(other);omittedEdges.add(e.traceId);continue}
      edges.set(e.traceId,e)
      if(!wasVisited)next.push(other)
    }
    frontier=next
  }
  let probe=0
  if(!edgeLimited)for(const k of frontier){
    for(const {edge:e} of neighbors(k)){
      // A depth-boundary probe is conservative when its budget is exhausted.
      if(probe++>=edgeBudget||(matches(e)&&!edges.has(e.traceId))){depthLimited=true;break}
    }
    if(depthLimited)break
  }
  for(const k of [...omittedNodes])if(visited.has(k))omittedNodes.delete(k)
  for(const id of [...omittedEdges])if(edges.has(id))omittedEdges.delete(id)

  const nodes=order.map(k=>{
    const n=known.get(k)
    return n?{key:k,...n,lane:laneOf(n.kind)}:{key:k,entityRef:k,kind:'unknown',label:k,quality:'unknown',lane:'unknown'}
  })
  const partial=omittedNodes.size>0||omittedEdges.size>0||edgeLimited
  const stopReasons=[...(omittedNodes.size?['node_budget']:[]),...(edgeLimited?['edge_budget']:[])]
  const result={state:partial?'partial':'ready',nodes:layoutLanes(nodes),
    edges:[...edges.values()].sort((a,b)=>byText(String(a.traceId),String(b.traceId))),
    partial,remaining:{nodes:omittedNodes.size,edges:omittedEdges.size+unscanned},nodeBudget:budget,maxDepth,
    edgeBudget:edgeBudget===Infinity?null:edgeBudget,scannedEdges:scanned,stopReasons,depthLimited,
    ...(!remainingExact?{remainingExact:false}:{})}
  return preparedGraphs.has(graph)?structuredClone(result):result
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
  const components=cycleComponents(result.edges)
  return {
    state:result.state,partial:result.partial,remaining:result.remaining,
    nodeRows:result.nodes.map(n=>({key:n.key,lane:n.lane,kind:n.kind,label:n.label,quality:n.quality??'unknown'})),
    edgeRows:result.edges.map(e=>({traceId:e.traceId,from:nodeKey(e.from),to:nodeKey(e.to),relation:e.relation,
      role:e.role??'unknown',reviewState:e.reviewState??'unknown',resolutionState:e.resolutionState??'unknown',
      directness:directness(e),cycle:components.get(nodeKey(e.from))===components.get(nodeKey(e.to))}))
  }
}

function cycleComponents(edges){
  const out=new Map(), incoming=new Map()
  const add=(map,a,b)=>{if(!map.has(a))map.set(a,[]);map.get(a).push(b)}
  for(const e of edges){const a=nodeKey(e.from),b=nodeKey(e.to);add(out,a,b);add(incoming,b,a)}
  const seen=new Set(), order=[]
  for(const start of new Set([...out.keys(),...incoming.keys()])){
    if(seen.has(start))continue
    seen.add(start);const stack=[[start,0]]
    while(stack.length){
      const top=stack.at(-1), next=out.get(top[0])||[]
      if(top[1]===next.length){order.push(top[0]);stack.pop();continue}
      const n=next[top[1]++];if(!seen.has(n)){seen.add(n);stack.push([n,0])}
    }
  }
  const components=new Map()
  for(const start of order.reverse()){
    if(components.has(start))continue
    const stack=[start];components.set(start,start)
    while(stack.length){for(const n of incoming.get(stack.pop())||[])if(!components.has(n)){components.set(n,start);stack.push(n)}}
  }
  return components
}

// State and operation rules for the trace graph (docs/71 6.3). Pure logic: the
// host supplies source navigation, comparison and ReviewDrawer callbacks.
const key=nodeKey
export function nodeReference(node){
  const ref=node.entityRef
  if(!node.fieldRef)return ref
  return typeof ref==='string'?{id:ref,fieldId:node.fieldRef}:{...ref,fieldId:node.fieldRef}
}

export function createTraceGraph({snapshotId,profileId,host,nodeBudget=100}){
  const nodes=new Map(), edges=new Map(), expanded=new Set()
  const cursors=new Map(), pending=new Map(), incomplete=new Map(), droppedNodes=new Set()
  let selection=null, view={panX:0,panY:0,zoom:1}, partial=null
  let filter={relationKinds:null,reviewStates:null}, collapsed=new Set()
  const log=[], saved=[]
  const note=(op,detail)=>log.push({op,...detail})
  const nodeVisible=id=>!collapsed.has(id)
  const edgeVisible=e=>(!filter.relationKinds||filter.relationKinds.has(e.relation))&&
    (!filter.reviewStates||filter.reviewStates.has(e.reviewState))&&nodeVisible(key(e.from))&&nodeVisible(key(e.to))
  function selectionVisible(){
    if(!selection)return true
    if(selection.kind==='node')return nodeVisible(selection.id)
    const e=edges.get(selection.id)
    return !!e&&edgeVisible(e)
  }
  const hiddenNotice=()=>selection&&!selectionVisible()
    ?{selectionHidden:true,message:'選択中の項目は折畳/フィルタで非表示です（選択は保持）'}
    :{selectionHidden:false}

  // Nodes dedupe by identity, edges by traceId; cycle edges are kept.
  // Nodes over budget are not added and are reported as partial.
  function merge(response,source='initial'){
    const current=host.current?.()||{snapshotId,profileId}
    if(current.snapshotId!==snapshotId||current.profileId!==profileId||
       response.snapshotId!==snapshotId||response.profileId!==profileId){
      note('merge-rejected',{reason:'version'})
      return {accepted:false,state:'stale'}
    }
    let invalid=0
    for(const n of response.nodes||[]){
      const id=key(n)
      if(id===null){invalid++;continue}
      if(nodes.has(id))continue
      if(nodes.size>=nodeBudget){droppedNodes.add(id);continue}
      nodes.set(id,{...n,id})
      droppedNodes.delete(id)
    }
    for(const e of response.edges||[]){
      if(edges.has(e.traceId))continue
      if(!nodes.has(key(e.from))||!nodes.has(key(e.to)))continue
      edges.set(e.traceId,{...e,direct:typeof e.direct==='boolean'?e.direct:undefined})
    }
    const reported=typeof response.remaining==='number'?response.remaining:
      (response.remaining?.nodes||0)+(response.remaining?.edges||0)
    if(reported||invalid||response.partial)incomplete.set(source,reported+invalid)
    else incomplete.delete(source)
    const remaining=droppedNodes.size+[...incomplete.values()].reduce((a,b)=>a+b,0)
    partial=remaining||incomplete.size?{remaining}:null
    return {accepted:true,state:partial?'partial':'ready',partial}
  }

  return {
    nodes,edges,
    get selection(){return selection},
    get partial(){return partial},
    get log(){return log},
    merge,
    selectNode(id){
      if(!nodes.has(id))return {ok:false,state:'unknown'}
      selection={kind:'node',id}
      const sources=host.sourcesFor(nodeReference(nodes.get(id)))
      note('select-node',{id})
      return sources?.length?{ok:true,sources}:{ok:true,sources:[],state:'unknown'}
    },
    selectEdge(traceId){
      const e=edges.get(traceId)
      if(!e)return {ok:false,state:'unknown'}
      selection={kind:'edge',id:traceId}
      note('select-edge',{id:traceId})
      host.compare(e.from,e.to,e)
      return {ok:true,from:e.from,to:e.to,direct:e.direct,resolutionState:e.resolutionState}
    },
    async expand(id){
      if(!nodes.has(id))return {ok:false,state:'unknown'}
      if(expanded.has(id))return {ok:true,state:'ready',unchanged:true}
      if(pending.has(id))return pending.get(id)
      const work=(async()=>{
        let response
        try{response=await host.neighbors(nodeReference(nodes.get(id)),{cursor:cursors.get(id)??0})}
        catch{
          const current=host.current?.()
          if(current&&(current.snapshotId!==snapshotId||current.profileId!==profileId)){
            note('expand-rejected',{id,reason:'version'})
            return {ok:false,state:'stale'}
          }
          note('expand-failed',{id});return {ok:false,state:'error',retry:true}
        }
        const result=merge(response,id)
        if(result.accepted){
          if((typeof response.nextCursor==='string'&&response.nextCursor&&response.nextCursor!==cursors.get(id))||
            (Number.isSafeInteger(response.nextCursor)&&response.nextCursor>(cursors.get(id)??0)))cursors.set(id,response.nextCursor)
          else{cursors.delete(id);expanded.add(id)}
        }
        note('expand',{id,accepted:result.accepted})
        return {ok:result.accepted,...result}
      })()
      pending.set(id,work)
      try{return await work}finally{pending.delete(id)}
    },
    setFilter(next){
      filter={...filter,...next}
      note('filter',{})
      return hiddenNotice()
    },
    toggleCollapse(id){
      if(collapsed.has(id))collapsed.delete(id);else collapsed.add(id)
      note('collapse',{id})
      return hiddenNotice()
    },
    setView(next){view={...view,...next}},
    view:()=>({...view}),
    expandedIds:()=>[...expanded],
    visibleEdges:()=>[...edges.values()].filter(edgeVisible),
    visibleNodes:()=>[...nodes.values()].filter(n=>nodeVisible(n.id)),
    collapsedIds:()=>[...collapsed],
    selectionNotice:hiddenNotice,
    leave(){
      saved.push({expanded:new Set(expanded),cursors:new Map(cursors),selection,view:{...view},collapsed:new Set(collapsed),
        filter:{...filter},snapshotId,profileId})
      note('leave',{})
    },
    back(current={snapshotId,profileId}){
      const s=saved.pop()
      if(!s)return {ok:false,state:'unknown'}
      if(s.snapshotId!==current.snapshotId||s.profileId!==current.profileId){
        note('restore-rejected',{reason:'version'})
        return {ok:false,state:'stale'}
      }
      expanded.clear();s.expanded.forEach(x=>expanded.add(x))
      cursors.clear();s.cursors.forEach((v,k)=>cursors.set(k,v))
      selection=s.selection;view=s.view;collapsed=s.collapsed;filter=s.filter
      note('back',{})
      return {ok:true,view:{...view},selection,...hiddenNotice()}
    },
    // Approval never changes state here; ReviewDrawer owns the decision.
    requestApproval(traceId){
      const e=edges.get(traceId)
      if(!e)return {ok:false,state:'unknown'}
      host.openReviewDrawer(e)
      note('delegate-review',{id:traceId})
      return {ok:true,delegated:true,reviewState:e.reviewState}
    }
  }
}
