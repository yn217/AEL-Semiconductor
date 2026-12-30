// Tab-local recovery only. Snapshot and source identity are part of the key.
export function clearManualSessionDrafts(storage){
  const prefixes=['sael:manual-requirement:v1:','sael:manual-requirement:v2:',
    'sael:manual-requirement-submission:v1:','sael:manual-requirement-submission:v2:']
  try{
    const keys=[]
    for(let i=0;i<storage.length;i++){
      const key=storage.key(i)
      if(key&&(prefixes.some(prefix=>key.startsWith(prefix))||
        key==='sael:manual-requirement-continuation:v1'))keys.push(key)
    }
    for(const key of keys)storage.removeItem(key)
  }catch{}
}

export function draftRecovery(storage, identity){
  const legacyKey='sael:manual-requirement:v1:'+JSON.stringify([
    identity.snapshotId,identity.profileId,identity.artifactId,identity.contentHash,identity.range])
  const key=identity.projectId!=null?'sael:manual-requirement:v2:'+JSON.stringify([
    identity.projectId,identity.snapshotId,identity.profileId,identity.artifactId,identity.contentHash,identity.range]):legacyKey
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
      try{storage.setItem(key,JSON.stringify({version:1,updatedAt:Date.now(),value}));return true}catch{return false}
    },
    clear(){try{storage.removeItem(key)}catch{}}
  }
}

// Offer an explicit copy when only the snapshot changed. Never reinterpret a
// draft against another source hash, range, profile or project.
export function previousDrafts(storage,identity){
  if(identity.projectId==null)return []
  const prefix='sael:manual-requirement:v2:', found=[]
  try{
    for(let i=0;i<Math.min(storage.length,5000);i++){
      const key=storage.key(i)
      if(!key?.startsWith(prefix))continue
      let parts
      try{parts=JSON.parse(key.slice(prefix.length))}catch{continue}
      if(!Array.isArray(parts)||parts.length!==6)continue
      const [projectId,snapshotId,profileId,artifactId,contentHash,range]=parts
      if(projectId!==identity.projectId||snapshotId===identity.snapshotId||profileId!==identity.profileId||
        artifactId!==identity.artifactId||contentHash!==identity.contentHash||range!==identity.range)continue
      const candidate={projectId,snapshotId,profileId,artifactId,contentHash,range}
      const value=draftRecovery(storage,candidate).read()
      if(value){
        let updatedAt=0
        try{updatedAt=JSON.parse(storage.getItem(key)).updatedAt||0}catch{}
        found.push({snapshotId,value,updatedAt})
      }
    }
  }catch{}
  return found.sort((a,b)=>b.updatedAt-a.updatedAt).slice(0,5)
}

// Store only the request identifier and a digest in the tab. A retry of an
// uncertain write must use the same identifier and identical payload.
export function submissionRecovery(storage,identity){
  const parts=[identity.snapshotId,identity.profileId,identity.artifactId,identity.contentHash,identity.range]
  const key=identity.projectId!=null?'sael:manual-requirement-submission:v2:'+JSON.stringify([identity.projectId,...parts]):
    'sael:manual-requirement-submission:v1:'+JSON.stringify(parts)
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
