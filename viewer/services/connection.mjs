// Guard browser-side mutations while the local Core is unreachable or stale.
// The Core still validates the snapshot and session on every write.
let writable=true
import {createReadCoalescer} from './read-coalescer.mjs'
const reads=createReadCoalescer()

export function statusMode(snapshot,status){
  if(snapshot.instanceId&&status.instanceId!==snapshot.instanceId)return 'restarted'
  if(status.problem)return 'problem'
  return status.snapshotId!==snapshot.snapshotId?'stale':'online'
}

export function setWritable(value){
  if(writable&&!value)reads.clear()
  writable=Boolean(value)
}

export function request(input,options={}){
  const method=(options.method||'GET').toUpperCase()
  if(!writable&&['POST','PUT','PATCH','DELETE'].includes(method))
    return Promise.reject(Error('Coreに接続できないか、表示版が古いため保存できません。再接続してください。'))
  return reads.read(input,options)
}
