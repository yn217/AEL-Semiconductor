import assert from 'node:assert/strict'
import {request,setWritable,statusMode,changeNoticeKey,isPersistentRequest,validChangeNotice} from '../viewer/services/connection.mjs'

const snapshot={instanceId:'first',snapshotId:'same'}
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'same'}),'online')
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'new'}),'stale')
assert.equal(statusMode(snapshot,{instanceId:'first',snapshotId:'same',problem:true}),'problem')
assert.equal(statusMode(snapshot,{instanceId:'second',snapshotId:'same'}),'restarted')
assert.equal(statusMode(snapshot,{snapshotId:'same'}),'restarted')

const calls=[]
globalThis.fetch=(...args)=>{calls.push(args);return Promise.resolve({ok:true})}
await request('/save',{method:'POST'})
setWritable(false)
await request('/source')
await assert.rejects(request('/save',{method:'POST'}),/保存できません/)
await assert.rejects(request('/save',{method:'delete'}),/保存できません/)
assert.equal(calls.length,2)
setWritable(true)
await request('/save',{method:'POST'})
assert.equal(calls.length,3)
console.log('Connection write guard OK')

const notices=[]
Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{setItem:(key,value)=>notices.push([key,value])}})
globalThis.fetch=async()=>({ok:true,status:200})
await request('/api/v1/manual-requirements',{method:'POST',body:'secret'})
await request('/api/v1/gap-draft-bundle',{method:'POST'})
assert.equal(notices.length,1)
assert.equal(notices[0][0],changeNoticeKey)
assert.equal(validChangeNotice(notices[0][1]),true)
assert.deepEqual(Object.keys(JSON.parse(notices[0][1])).sort(),['nonce','version'])
for(const [route,write,read] of [
  ['/api/v1/formal-workbench','formal-run','run-preview'],
  ['/api/v1/run-action','plan-pause','priority-preview']
]){
  assert.equal(isPersistentRequest(route,'POST',JSON.stringify({operation:write})),true)
  assert.equal(isPersistentRequest(route,'POST',JSON.stringify({operation:read})),false)
  assert.equal(isPersistentRequest(route,'POST','invalid'),false)
}
assert.equal(isPersistentRequest('/api/v1/reviews','GET'),false)
for(const operation of ['page','history'])
  assert.equal(isPersistentRequest('/api/v1/spec-review','POST',JSON.stringify({operation})),false)
assert.equal(isPersistentRequest('/api/v1/spec-review','POST',JSON.stringify({operation:'write'})),true)
assert.equal(isPersistentRequest('/api/v1/eda-candidate-import','POST',JSON.stringify({action:'review'})),false)
assert.equal(isPersistentRequest('/api/v1/eda-candidate-import','POST',JSON.stringify({action:'publish',confirmed:true})),true)
assert.equal(isPersistentRequest('/api/v1/eda-candidate-import','POST','invalid'),false)
for(const operation of ['page','preview','bulk-preview','gate-input']){
  assert.equal(isPersistentRequest('/api/v1/human-review-action','POST',JSON.stringify({operation})),false)
}
for(const operation of ['commit','bulk-commit']){
  assert.equal(isPersistentRequest('/api/v1/human-review-action','POST',JSON.stringify({operation})),true)
}
assert.equal(isPersistentRequest('/api/v1/human-review-action','POST','invalid'),false)
await request('/api/v1/eda-candidate-import',{method:'POST',body:JSON.stringify({action:'review'})})
assert.equal(notices.length,1)
await request('/api/v1/eda-candidate-import',{method:'POST',body:JSON.stringify({action:'publish',confirmed:true})})
assert.equal(notices.length,2)
assert.equal(validChangeNotice('{broken'),false)
globalThis.fetch=async()=>({ok:false,status:409})
await request('/api/v1/reviews',{method:'POST'})
assert.equal(notices.length,2)

// An expired session invalidates pending reads and cannot be reopened by a status poll.
let finishRead,readSignal
globalThis.fetch=(url,options)=>{
  if(url==='/slow'){
    readSignal=options.signal
    return new Promise(resolve=>{finishRead=resolve})
  }
  return Promise.resolve({status:url==='/expired'?401:403})
}
assert.equal((await request('/forbidden')).status,403)
const slow=request('/slow')
const expired=request('/expired')
await assert.rejects(expired,{name:'AbortError'})
assert.equal(readSignal.aborted,true)
finishRead({status:200})
await assert.rejects(slow,{name:'AbortError'})
setWritable(true)
await assert.rejects(request('/source'),{name:'AbortError'})
await assert.rejects(request('/save',{method:'POST'}),{name:'AbortError'})
console.log('Permission revocation fence OK')
