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
