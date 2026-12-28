// Trace-dock rows retain the owning requirement, including child requirements.
// Resolve each owner's specification separately before showing a comparison.
export async function loadDockComparison({requirementId,profileId,snapshotId,instance,condition,get,
  resolveArtifact=()=>null,maxPages=5}){
  const rows=[],warnings=[]
  let truncated=false
  for(const state of ['approved','proposed','reproposed','stale']){
    let start=0
    for(let page=0;page<maxPages;page++){
      const data=await get('trace-dock/'+requirementId+'?'+new URLSearchParams({start:String(start),state}))
      if(!Array.isArray(data.items)||!Number.isInteger(data.total))throw Error('関連付け応答が不正です。')
      rows.push(...data.items.filter(row=>row.trace?.relation==='implemented_by'&&
        (!row.trace.scope?.length||row.trace.scope.includes(profileId))))
      const next=start+data.items.length
      if(next>=data.total)break
      if(next<=start)throw Error('関連付けページを進められません。')
      start=next
      if(page===maxPages-1)truncated=true
    }
  }
  const owners=[...new Set(rows.filter(r=>r.trace.reviewState!=='stale').map(r=>r.owner))]
  const sources=new Map()
  for(let i=0;i<owners.length;i+=8){
    await Promise.all(owners.slice(i,i+8).map(async owner=>{
      const anchors=[]
      let start=0
      for(let page=0;page<maxPages;page++){
        const data=await get('trace-dock-sources/'+owner+'?start='+start)
        if(!Array.isArray(data.items)||!Number.isInteger(data.total))throw Error('仕様原文の応答が不正です。')
        anchors.push(...data.items.map(item=>item.anchor).filter(a=>a?.valid&&a.snapshot?.span))
        const next=start+data.items.length
        if(next>=data.total)break
        if(next<=start)throw Error('仕様原文のページを進められません。')
        start=next
        if(page===maxPages-1)truncated=true
      }
      sources.set(owner,anchors)
    }))
  }
  const view=a=>{
    const file=resolveArtifact(a?.artifact)
    if(!a?.valid||!a.snapshot?.span||!file?.hash||
      (file.contentHash&&file.contentHash!==a.snapshot.contentHash))return null
    return {id:a.id,artifact:a.artifact,hash:file.hash,span:a.snapshot.span,path:file.path}
  }
  const pairs=[],seen=new Set()
  for(const row of rows){
    const trace=row.trace
    if(trace.reviewState==='stale'){warnings.push({severity:'warning',message:trace.id+' の関連付けは失効しています。'});continue}
    const rtl=view(row.anchor),specs=(sources.get(row.owner)||[]).map(view).filter(Boolean)
    if(!rtl||trace.from?.id!==row.owner||trace.to?.id!==rtl.artifact)continue
    // Multiple source ranges share a requirement-level trace, not a direct range link.
    for(const spec of specs){
      const id=trace.id+'-'+rtl.id+'-'+spec.id
      if(seen.has(id))continue
      if(pairs.length>=256){truncated=true;break}
      seen.add(id)
      pairs.push({id,traceId:trace.id,reviewState:trace.reviewState,owner:row.owner,spec,rtl,
        association:specs.length>1?'requirement':'single'})
    }
  }
  if(truncated)warnings.push({severity:'warning',message:'関連付けの表示上限に達しました。'})
  if(rows.length&&!pairs.length)warnings.push({severity:'warning',message:'版固定の仕様原文とRTLの対応を確定できません。'})
  if(pairs.some(p=>p.reviewState!=='approved'))warnings.push({severity:'warning',message:'未承認の関連付けを含みます。'})
  return {snapshotId,profileId,requirementId,instance,condition,pairs,warnings,
    axes:pairs.some(p=>p.reviewState==='approved')?{rtlCorrespondence:'present'}:{}}
}
