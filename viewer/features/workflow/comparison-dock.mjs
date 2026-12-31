// Resolve source ranges in bounded batches. Review-state pages are read in
// parallel so the first comparisons can be used while later pages are loading.
export async function loadDockComparison({requirementId,profileId,snapshotId,instance,condition,get,
  resolveArtifact=()=>null,maxPages=5,onProgress=()=>{}}){
  const warnings=[],pairs=[],seen=new Set(),sources=new Map()
  const context={snapshotId,profileId,requirementId,instance,condition}
  let truncated=false,matched=0
  const view=a=>{
    const file=resolveArtifact(a?.artifact)
    if(!a?.valid||!a.snapshot?.span||!file?.hash||
      (file.contentHash&&file.contentHash!==a.snapshot.contentHash))return null
    return {id:a.id,artifact:a.artifact,hash:file.hash,span:a.snapshot.span,path:file.path}
  }
  const result=(partial=false)=>({...context,pairs:[...pairs],
    warnings:[...warnings,...(partial?[{severity:'info',message:'残りの関連付け・仕様原文を取得中です。'}]:[])],
    axes:pairs.some(p=>p.reviewState==='approved')?{rtlCorrespondence:'present'}:{}})
  const sourceRequests=new Map()
  function fetchSources(owner){
    if(sourceRequests.has(owner))return sourceRequests.get(owner)
    const pending=loadSources(owner)
    sourceRequests.set(owner,pending)
    return pending
  }
  async function loadSources(owner){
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
    sources.set(owner,anchors.map(view).filter(Boolean))
  }
  async function addRows(rows){
    const eligible=[]
    for(const row of rows){
      const trace=row.trace
      if(trace?.relation!=='implemented_by'||trace.scope?.length&&!trace.scope.includes(profileId))continue
      matched++
      if(trace.reviewState==='stale'){
        warnings.push({severity:'warning',message:trace.id+' の関連付けは失効しています。'});continue
      }
      const rtl=view(row.anchor)
      if(rtl&&trace.from?.id===row.owner&&trace.to?.id===rtl.artifact)eligible.push({row,rtl})
    }
    for(let i=0;i<eligible.length;i++){
      if(pairs.length>=256){truncated=true;return}
      const {row,rtl}=eligible[i],trace=row.trace
      if(!sources.has(row.owner)){
        // Start nearby reads together, then consume in display order without
        // waiting for the slowest member of the batch. Attach rejection handlers
        // immediately so a later read cannot become an unhandled rejection.
        const owners=[...new Set(eligible.slice(i,i+8).map(x=>x.row.owner))]
        for(const id of owners)fetchSources(id).catch(()=>{})
        await fetchSources(row.owner)
      }
      const specs=sources.get(row.owner)||[]
      for(const spec of specs){
        const id=trace.id+'-'+rtl.id+'-'+spec.id
        if(seen.has(id))continue
        if(pairs.length>=256){truncated=true;return}
        seen.add(id)
        pairs.push({id,traceId:trace.id,reviewState:trace.reviewState,owner:row.owner,spec,rtl,
          association:specs.length>1?'requirement':'single'})
      }
      if(pairs.length&&i%8===0)onProgress(result(true))
    }
  }
  let frontier=['approved','proposed','reproposed','stale'].map(state=>({state,start:0}))
  for(let page=0;page<maxPages&&frontier.length;page++){
    const pages=await Promise.all(frontier.map(async ({state,start})=>{
      const data=await get('trace-dock/'+requirementId+'?'+new URLSearchParams({start:String(start),state}))
      if(!Array.isArray(data.items)||!Number.isInteger(data.total))throw Error('関連付け応答が不正です。')
      const next=start+data.items.length
      if(next<data.total&&next<=start)throw Error('関連付けページを進められません。')
      return {items:data.items,continuation:next<data.total?{state,start:next}:null}
    }))
    await addRows(pages.flatMap(p=>p.items))
    frontier=pages.map(p=>p.continuation).filter(Boolean)
    if(pairs.length>=256){if(frontier.length)truncated=true;break}
    if(frontier.length&&page+1<maxPages)onProgress(result(true))
  }
  if(frontier.length)truncated=true
  if(truncated)warnings.push({severity:'warning',message:'関連付けの表示上限に達しました。'})
  if(matched&&!pairs.length)warnings.push({severity:'warning',message:'版固定の仕様原文とRTLの対応を確定できません。'})
  if(pairs.some(p=>p.reviewState!=='approved'))warnings.push({severity:'warning',message:'未承認の関連付けを含みます。'})
  return result()
}


// Yield bounded pages without losing the remainder of a trace or source page.
export async function* comparisonDockPages({requirementId,profileId,snapshotId,instance,condition,get,
  resolveArtifact=()=>null,pageSize=256}){
  if(!Number.isSafeInteger(pageSize)||pageSize<1||pageSize>256)throw Error('Invalid page size')
  const context={requirementId,profileId,snapshotId,instance,condition}
  const view=a=>{
    const file=resolveArtifact(a?.artifact)
    if(!a?.valid||!a.snapshot?.span||!file?.hash||
      (file.contentHash&&file.contentHash!==a.snapshot.contentHash))return null
    return {id:a.id,artifact:a.artifact,hash:file.hash,span:a.snapshot.span,path:file.path}
  }
  const read=async(path,start)=>{
    const data=await get(path)
    if(!Array.isArray(data.items)||!Number.isSafeInteger(data.total)||
      start+data.items.length>data.total||(!data.items.length&&start<data.total))
      throw Error('関連付けページの応答が不正です。')
    return data
  }
  let frontier=['approved','proposed','reproposed','stale'].map(state=>({state,start:0}))
  let pairs=[],warnings=[],matched=0,emitted=0
  const result=done=>({...context,pairs,warnings:[...warnings],done,
    axes:emitted||pairs.length?{rtlCorrespondence:'present'}:{}})
  while(frontier.length){
    const pages=await Promise.all(frontier.map(async ({state,start})=>{
      const data=await read('trace-dock/'+requirementId+'?'+new URLSearchParams({start:String(start),state}),start)
      const next=start+data.items.length
      return {items:data.items,next:next<data.total?{state,start:next}:null}
    }))
    frontier=pages.map(p=>p.next).filter(Boolean)
    for(const row of pages.flatMap(p=>p.items)){
      const trace=row.trace
      if(trace?.relation!=='implemented_by'||trace.scope?.length&&!trace.scope.includes(profileId))continue
      matched++
      if(trace.reviewState==='stale'){
        if(warnings.length<30)warnings.push({severity:'warning',message:trace.id+' の関連付けは失効しています。'})
        continue
      }
      if(!['approved','proposed','reproposed'].includes(trace.reviewState))continue
      const rtl=view(row.anchor)
      if(!rtl||trace.from?.id!==row.owner||trace.to?.id!==rtl.artifact)continue
      if(trace.reviewState!=='approved'&&!warnings.some(w=>w.code==='unapproved'))
        warnings.push({code:'unapproved',severity:'warning',message:'未承認の関連付けを含みます。'})
      let start=0
      while(true){
        const source=await read('trace-dock-sources/'+row.owner+'?start='+start,start)
        for(const item of source.items){
          const spec=view(item.anchor)
          if(!spec)continue
          pairs.push({id:trace.id+'-'+rtl.id+'-'+spec.id,traceId:trace.id,reviewState:trace.reviewState,
            owner:row.owner,spec,rtl,association:'requirement'})
          if(pairs.length===pageSize){
            yield result(false)
            emitted+=pairs.length;pairs=[]
          }
        }
        start+=source.items.length
        if(start>=source.total)break
      }
    }
  }
  if(matched&&!emitted&&!pairs.length)
    warnings.push({severity:'warning',message:'版固定の仕様原文とRTLの対応を確定できません。'})
  yield result(true)
}
