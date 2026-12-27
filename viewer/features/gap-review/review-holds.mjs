// Session-local review drafts. A hold is never a persisted review decision.
export function createReviewHolds(storage,{projectId,profileId,snapshotId}){
  const key='sael:review-holds:v1:'+JSON.stringify([projectId,profileId,snapshotId])
  const entries=new Map()
  const validId=id=>typeof id==='string'&&/^[A-Za-z][A-Za-z0-9_.:-]{0,159}$/.test(id)
  function valid(id,reason){return validId(id)&&typeof reason==='string'&&reason.trim().length>0&&reason.length<=4000}
  try{
    const saved=JSON.parse(storage.getItem(key)||'null')
    if(saved?.version===1&&Array.isArray(saved.entries))
      for(const row of saved.entries.slice(0,100)){
        if(!Array.isArray(row))continue
        const [id,entry]=row
        if(valid(id,entry?.reason)&&['Trace','VerificationPattern'].includes(entry.kind))entries.set(id,entry)
      }
  }catch{}
  function persist(){
    try{storage.setItem(key,JSON.stringify({version:1,entries:[...entries]}));return true}catch{return false}
  }
  return {
    list:()=>[...entries],
    put(id,reason,kind){
      if(!['Trace','VerificationPattern'].includes(kind)||!valid(id,reason)||(!entries.has(id)&&entries.size>=100))return {accepted:false,persisted:false}
      entries.set(id,{reason:reason.trim(),kind});return {accepted:true,persisted:persist()}
    },
    remove(id){entries.delete(id);return persist()},
    clear(){entries.clear();try{storage.removeItem(key)}catch{}},
    revoke(){
      entries.clear()
      try{
        const keys=Array.from({length:storage.length},(_,i)=>storage.key(i))
        for(const k of keys)if(k?.startsWith('sael:review-holds:v1:'))storage.removeItem(k)
      }catch{}
    }
  }
}
