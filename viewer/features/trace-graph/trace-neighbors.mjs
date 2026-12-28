// Load real Trace records behind the forward/reverse indexes. Index rows may
// describe multi-hop paths or source/coverage associations, so they are never
// converted directly into graph edges.
const TRACE_RELATIONS=new Set(['implemented_by','verified_by','observed_by','realized_by','evidenced_by'])
const ID=/^[A-Z][A-Z0-9_-]*$/

// The Core owns ordering and signs cursors. Fetch one bounded page per interaction.
export async function indexedTracePage({ref,snapshotId,profileId,get,mode='edges',cursor=null}){
  const id=typeof ref==='string'?ref:ref?.id
  if(!ID.test(id??''))throw Error('近傍の対象が未判定です')
  const q=new URLSearchParams({snapshot:snapshotId,profile:profileId,entity:id,mode})
  if(ref?.fieldId)q.set('field',ref.fieldId)
  if(typeof cursor==='string'&&cursor)q.set('cursor',cursor)
  const response=await get('trace-neighbors?'+q)
  const data=response?.data
  if(response?.snapshotId!==snapshotId||response?.profileId!==profileId||data?.snapshotId!==snapshotId||data?.profileId!==profileId)
    throw Error('近傍の版が一致しません')
  return {...data,nextCursor:response.nextCursor??null,remaining:data.remainingCandidates||0}
}

export async function loadTraceNeighbors({ref,kind,get,snapshotId,profileId,nodeFor,rememberSource,maxPages=5,cursor=0}){
  const id=typeof ref==='string'?ref:ref?.id
  if(!ID.test(id??'')||!kind)throw Error('近傍の対象が未判定です')
  const requirement=kind==='requirement'
  const action=requirement?'forward-target':'reverse-target'
  const traceIds=new Set(), sources=[], nodes=new Map(), edges=[], anchorOwners=new Map()
  if(!Number.isSafeInteger(cursor)||cursor<0)throw Error('近傍カーソルが不正です')
  let start=cursor,total=0
  for(let page=0;page<maxPages;page++){
    const data=await get(`${action}/${id}?start=${start}&size=20`)
    if(data?.[requirement?'requirement':'target']!==id||!Array.isArray(data.items)||!Number.isInteger(data.total))
      throw Error('近傍ページの応答が不正です')
    total=data.total
    for(const row of data.items){
      if(requirement&&row.via==='sourceAnchors'&&row.anchor&&row.anchorValid&&row.span){
        sources.push({owner:id,anchor:{id:row.anchor,valid:true,artifact:row.target,snapshot:{span:row.span}}})
      }
      // Only these rows originate in trace relations. A path contains the IDs
      // of its actual edges, each of which is fetched separately below.
      if(requirement||TRACE_RELATIONS.has(row.relation)){
        if(row.via==='sourceAnchors')continue
        for(const part of String(row.via??'').split('/'))if(ID.test(part))traceIds.add(part)
      }
    }
    const next=start+data.items.length
    if(next>=total) {start=total;break}
    if(next<=start)throw Error('近傍ページを進められません')
    start=next
  }
  // Keep concurrent requests bounded even for dense shared checkers.
  const ids=[...traceIds]
  for(let i=0;i<ids.length;i+=8){
    const records=await Promise.all(ids.slice(i,i+8).map(tid=>get('trace/'+tid,true)))
    for(const trace of records){
      if(!trace||trace.kind!=='Trace'||!trace.from?.id||!trace.to?.id)continue
      const from=trace.from,to=trace.to
      if(from.id!==id&&to.id!==id)continue
      if(ref?.fieldId&&[from,to].some(endpoint=>endpoint.id===id&&endpoint.fieldId&&endpoint.fieldId!==ref.fieldId))continue
      for(const endpoint of [from,to]){
        const node=nodeFor(endpoint)
        const key=endpoint.id+(endpoint.fieldId?'#'+endpoint.fieldId:'')
        if(!nodes.has(key))nodes.set(key,node)
      }
      edges.push({traceId:trace.id,from,to,relation:trace.relation||'unknown',role:trace.role||'unknown',
        reviewState:trace.reviewState||'unknown',resolutionState:trace.resolutionState||'unknown',direct:true})
      for(const link of trace.anchors||[]){
        if(!link.anchorId)continue
        if(!anchorOwners.has(link.anchorId))anchorOwners.set(link.anchorId,new Set())
        anchorOwners.get(link.anchorId).add(to.id)
      }
    }
  }
  const anchorIds=[...anchorOwners.keys()]
  for(let i=0;i<anchorIds.length;i+=8){
    const batch=anchorIds.slice(i,i+8)
    const anchors=await Promise.all(batch.map(aid=>get('anchor/'+aid,true)))
    for(const anchor of anchors)if(anchor?.valid&&anchor.snapshot?.span&&anchorOwners.get(anchor.id)?.has(anchor.artifact))
      sources.push({owner:anchor.artifact,anchor})
  }
  for(const {owner,anchor} of sources)rememberSource(owner,anchor)
  return {snapshotId,profileId,nodes:[...nodes.values()],edges,remaining:Math.max(0,total-start),
    nextCursor:start<total?start:null}
}
