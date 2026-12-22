// State and operation rules for the trace graph (docs/71 6.3). Pure logic: the
// host supplies source navigation, comparison and ReviewDrawer callbacks.
const key=ref=>typeof ref==='string'?ref:ref.id+(ref.fieldId?'#'+ref.fieldId:'')

export function createTraceGraph({snapshotId,profileId,host,nodeBudget=100}){
  const nodes=new Map(), edges=new Map(), expanded=new Set()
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
  function merge(response){
    if(response.snapshotId!==snapshotId||response.profileId!==profileId){
      note('merge-rejected',{reason:'version'})
      return {accepted:false,state:'stale'}
    }
    let dropped=0
    for(const n of response.nodes||[]){
      const id=key(n.entityRef)
      if(nodes.has(id))continue
      if(nodes.size>=nodeBudget){dropped++;continue}
      nodes.set(id,{...n,id})
    }
    for(const e of response.edges||[]){
      if(edges.has(e.traceId))continue
      if(!nodes.has(key(e.from))||!nodes.has(key(e.to)))continue
      edges.set(e.traceId,{...e,direct:e.direct===true})
    }
    const remaining=dropped+(response.remaining||0)
    partial=remaining?{remaining}:null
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
      const sources=host.sourcesFor(nodes.get(id).entityRef)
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
      let response
      try{response=await host.neighbors(nodes.get(id).entityRef)}
      catch{note('expand-failed',{id});return {ok:false,state:'error',retry:true}}
      const result=merge(response)
      if(result.accepted)expanded.add(id)
      note('expand',{id,accepted:result.accepted})
      return {ok:result.accepted,...result}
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
    leave(){
      saved.push({expanded:new Set(expanded),selection,view:{...view},collapsed:new Set(collapsed),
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
