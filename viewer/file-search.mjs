const kinds=new Set(['spec','rtl','test','uvm','sva','checker','coverage'])

export function isComparableArtifact(record){
  return record.kind==='Artifact'&&(kinds.has(record.artifactKind)||
    record.artifactKind==='log'&&/\.(log|txt|json|jsonl|csv|out)$/i.test(record.path||''))
}

export function fileCatalog(records,allArtifacts=false){
  return records.filter(r=>allArtifacts?r.kind==='Artifact'&&!!r.hash&&!!r.path:isComparableArtifact(r))
    .map(r=>({id:r.id,text:(r.path+' '+r.id).toLocaleLowerCase()}))
}

// Run in the graph worker. Yield periodically so newer searches can cancel
// a long substring scan. Only IDs and the total cross back to the UI.
export async function searchFiles(catalog,term,isCurrent=()=>true,
    yieldControl=()=>new Promise(resolve=>setTimeout(resolve,0)),cache=null,offset=0){
  if(!Number.isSafeInteger(offset)||offset<0)throw Error('Invalid file page')
  const query=term.toLocaleLowerCase(), ids=[]
  if(!query){
    if(cache){cache.query='';cache.positions=null}
    return {ids:catalog.slice(offset,offset+100).map(r=>r.id),total:catalog.length}
  }
  const previous=cache?.positions&&query.startsWith(cache.query)?cache.positions:null
  const positions=cache?[]:null
  let total=0
  for(let i=0;i<(previous?previous.length:catalog.length);i++){
    if(i&&i%4096===0){
      await yieldControl()
      if(!isCurrent())return null
    }
    const index=previous?previous[i]:i
    if(catalog[index].text.includes(query)){
      if(total>=offset&&ids.length<100)ids.push(catalog[index].id)
      total++
      if(positions&&total<=200000)positions.push(index)
    }
  }
  if(cache&&isCurrent()){
    cache.query=query
    cache.positions=total<=200000?Uint32Array.from(positions):null
  }
  return isCurrent()?{ids,total}:null
}
