// Compare only reviewable link fields. Draft IDs and timestamps are generated
// independently and do not establish a change in the link's meaning.
export function traceCandidateDiff(before, after){
  if(!before||!after)return []
  const fields=['from','to','relation','role','anchors']
  const normalized=(trace,key)=>{
    if(key==='anchors')return (trace.anchors||[])
      .map(({anchorId,role,order})=>({anchorId,role,order})).sort((a,b)=>a.order-b.order)
    if(key==='from'||key==='to')return trace[key]?{id:trace[key].id,fieldId:trace[key].fieldId??null}:null
    return trace[key]??null
  }
  return fields.flatMap(field=>{
    const old=normalized(before,field), next=normalized(after,field)
    return JSON.stringify(old)===JSON.stringify(next)?[]:[{field,old,new:next}]
  })
}
