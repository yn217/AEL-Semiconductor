// Guard browser-side mutations while the local Core is unreachable or stale.
// The Core still validates the snapshot and session on every write.
let writable=true
import {createReadCoalescer} from './read-coalescer.mjs'
let permissionRevoked=false, permissionRevision=0, readAccess=new AbortController()
const reads=createReadCoalescer((input,options={})=>{
  if((options.method||'GET').toUpperCase()!=='GET')return fetch(input,options)
  const signal=options.signal?AbortSignal.any([options.signal,readAccess.signal]):readAccess.signal
  return fetch(input,{...options,signal})
})

function revokePermission(){
  if(permissionRevoked)return
  permissionRevoked=true;permissionRevision++;writable=false
  readAccess.abort();reads.clear()
  globalThis.dispatchEvent?.(new Event('sael:permission-revoked'))
}

function revokedError(){return new DOMException('認可が失効しました。画面を再読込してください。','AbortError')}

export function statusMode(snapshot,status){
  if(snapshot.instanceId&&status.instanceId!==snapshot.instanceId)return 'restarted'
  if(status.problem)return 'problem'
  return status.snapshotId!==snapshot.snapshotId?'stale':'online'
}

export function setWritable(value){
  if(permissionRevoked)return
  if(writable&&!value)reads.clear()
  writable=Boolean(value)
}

export function request(input,options={}){
  if(permissionRevoked)return Promise.reject(revokedError())
  const method=(options.method||'GET').toUpperCase()
  if(!writable&&['POST','PUT','PATCH','DELETE'].includes(method))
    return Promise.reject(Error('Coreに接続できないか、表示版が古いため保存できません。再接続してください。'))
  const revision=permissionRevision
  return reads.read(input,options).then(response=>{
    if(revision!==permissionRevision)throw revokedError()
    if(response.status===401){revokePermission();throw revokedError()}
    return response
  })
}
