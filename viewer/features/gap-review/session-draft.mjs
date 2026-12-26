// Tab-local recovery only. Snapshot and source identity are part of the key.
export function draftRecovery(storage, identity){
  const key='sael:manual-requirement:v1:'+JSON.stringify([
    identity.snapshotId,identity.profileId,identity.artifactId,identity.contentHash,identity.range
  ])
  return {
    read(){
      try{
        const record=JSON.parse(storage.getItem(key))
        const v=record?.value
        const fields=['id','title','statement','scope','parent','condition','reason']
        const rows=['id','condition','expected','timing','observables','exceptions']
        const valid=(obj,keys)=>obj&&keys.every(k=>typeof obj[k]==='string')
        return record?.version===1&&valid(v?.fields,fields)&&['leaf','composite','informative'].includes(v.fields.scope)&&
          Array.isArray(v.rows)&&v.rows.length<=500&&v.rows.every(r=>valid(r,rows))?v:null
      }catch{return null}
    },
    write(value){
      try{storage.setItem(key,JSON.stringify({version:1,value}));return true}catch{return false}
    },
    clear(){try{storage.removeItem(key)}catch{}}
  }
}

// Store only the request identifier and a digest in the tab. A retry of an
// uncertain write must use the same identifier and identical payload.
export function submissionRecovery(storage,identity){
  const key='sael:manual-requirement-submission:v1:'+JSON.stringify([
    identity.snapshotId,identity.profileId,identity.artifactId,identity.contentHash,identity.range
  ])
  const valid=v=>v&&/^[a-zA-Z0-9_-]{16,128}$/.test(v.requestId||'')&&/^[a-f0-9]{64}$/.test(v.fingerprint||'')&&
    /^[A-Z][A-Z0-9_-]{0,159}$/.test(v.target||'')
  return {
    read(){try{const v=JSON.parse(storage.getItem(key));return valid(v)?v:null}catch{return null}},
    write(v){if(!valid(v))return false;try{storage.setItem(key,JSON.stringify(v));return true}catch{return false}},
    clear(){try{storage.removeItem(key)}catch{}}
  }
}

export async function submissionFingerprint(payload){
  const bytes=new TextEncoder().encode(JSON.stringify(payload))
  const hash=await crypto.subtle.digest('SHA-256',bytes)
  return [...new Uint8Array(hash)].map(v=>v.toString(16).padStart(2,'0')).join('')
}

export async function checkSubmission(request,snapshot,target,requestId,signal){
  const status=await request('/api/status',{cache:'no-store',signal})
  if(!status.ok)return 'unknown'
  const current=await status.json()
  if(!current.snapshotId||current.indexing||current.problem||
    (snapshot.instanceId&&current.instanceId!==snapshot.instanceId))return 'unknown'
  const query=new URLSearchParams({snapshot:current.snapshotId,target,requestId})
  const response=await request('/api/v1/manual-submission-receipt?'+query,
    {signal,headers:{'X-SAEL-Session':snapshot.session||''}})
  if(!response.ok)return 'unknown'
  const result=await response.json()
  if(result.snapshotId!==current.snapshotId)return 'unknown'
  if(result.data?.state==='committed')return result.data.baseSnapshotId===snapshot.snapshotId?'committed':'conflict'
  if(result.data?.state==='conflict')return 'conflict'
  if(result.data?.state!=='not-found')return 'unknown'
  return current.snapshotId===snapshot.snapshotId?'not-found':'stale'
}
