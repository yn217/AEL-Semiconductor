// A trace relates a requirement's source anchors to implementation anchors.
// These edges describe that relationship, without asserting a finer pairing.
export function traceEdges(impact, requirement, lookup, options={}, limit=8){
  const {artifact,onlyAnchor,includeProposed=false}=options
  const edges=[], seen=new Set()
  if(!artifact||!impact)return edges
  for(const target of (impact.targets||[]).slice(0,256)){
    const dest=target.anchor
    if(!dest?.valid||dest.artifact!==artifact||(onlyAnchor&&dest.id!==onlyAnchor))continue
    for(const {t,node} of target.refs||[]){
      if(node?.id!==requirement.id)continue
      if(t.reviewState!=='approved'&&!(includeProposed&&t.reviewState==='proposed'))continue
      const owner=node.id===requirement.id?requirement:lookup(node.id)
      for(const id of owner?.sourceAnchors||[]){
        const source=lookup(id), key=id+'|'+dest.id+'|'+owner.id
        if(!source?.valid||seen.has(key))continue
        seen.add(key)
        edges.push({source,dest,owner:owner.id,trace:t.id,state:t.reviewState})
        if(edges.length>=limit)return edges
      }
    }
  }
  return edges
}

// Mounted source rows are ordered by line. Seek the first visible row and
// intersect with the anchor, including multiline anchors.
export function visibleSpanRow(rows,span,bounds){
  if(!bounds.width||!bounds.height)return null
  let lo=0,hi=rows.length
  while(lo<hi){
    const mid=(lo+hi)>>>1
    if(rows[mid].getBoundingClientRect().bottom<=bounds.top)lo=mid+1
    else hi=mid
  }
  for(let i=lo;i<rows.length;i++){
    const row=rows[i], line=Number(row.dataset.sourceLine)
    if(line>span.endLine)break
    if(line<span.startLine)continue
    const r=row.getBoundingClientRect(), top=Math.max(r.top,bounds.top), bottom=Math.min(r.bottom,bounds.bottom)
    if(top>=bounds.bottom)break
    if(bottom>top)return {y:(top+bottom)/2}
  }
  return null
}
