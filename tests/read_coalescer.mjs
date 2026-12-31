import assert from 'node:assert/strict'
import {createReadCoalescer} from '../viewer/services/read-coalescer.mjs'

const calls=[]
const reads=createReadCoalescer((url,options)=>new Promise((resolve,reject)=>{
  calls.push({url,options,resolve,reject})
}))
const url='/api/browse/'+'a'.repeat(64)+'/window/A'
const a=reads.read(url), b=reads.read(url)
await Promise.resolve()
assert.equal(calls.length,1)
calls[0].resolve(new Response('{"ok":true}'))
assert.deepEqual(await Promise.all([a.then(r=>r.json()),b.then(r=>r.json())]),[{ok:true},{ok:true}])

const c=reads.read(url,{headers:{'X-SAEL-Session':'one'}})
const d=reads.read(url,{headers:{'X-SAEL-Session':'two'}})
const controller=new AbortController()
const e=reads.read(url+'/native',{signal:controller.signal})
await Promise.resolve()
assert.equal(calls.length,4)
const native=calls.find(call=>call.url===url+'/native')
assert.ok(native)
const rejected=Promise.all([assert.rejects(c,{name:'AbortError'}),assert.rejects(d,{name:'AbortError'}),
  assert.rejects(e,{name:'AbortError'})])
reads.clear()
await rejected
assert.equal(native.options.signal.aborted,true)
native.resolve(new Response('ok'))
// Saturation queues distinct reads, shares queued keys and cancels on clear.
const boundedCalls=[]
const bounded=createReadCoalescer((url,options)=>new Promise((resolve,reject)=>{
  boundedCalls.push({url,options,resolve,reject})
}),1,1)
const first=bounded.read(url+'/1'), second=bounded.read(url+'/2'), joined=bounded.read(url+'/2')
await Promise.resolve()
assert.equal(boundedCalls.length,1)
await assert.rejects(bounded.read(url+'/3'),/queue is full/)
boundedCalls[0].resolve(new Response('first'))
assert.equal(await (await first).text(),'first')
await Promise.resolve()
assert.equal(boundedCalls.length,2)
boundedCalls[1].resolve(new Response('second'))
assert.deepEqual(await Promise.all([second,joined].map(async p=>(await p).text())),['second','second'])
const active=bounded.read(url+'/4'), queued=bounded.read(url+'/5')
const canceledReads=Promise.all([assert.rejects(active,{name:'AbortError'}),assert.rejects(queued,{name:'AbortError'})])
bounded.clear()
await canceledReads
// Clearing must not release capacity while an aborted fetch is still running.
const slowCalls=[]
const slow=createReadCoalescer((url,options)=>new Promise((resolve,reject)=>{
  slowCalls.push({url,options,resolve,reject})
}),1,1)
const old=slow.read(url+'/old')
await Promise.resolve()
const oldRejected=assert.rejects(old,{name:'AbortError'})
slow.clear()
await oldRejected
assert.equal(slowCalls[0].options.signal.aborted,true)
const fresh=slow.read(url+'/fresh')
await Promise.resolve()
assert.equal(slowCalls.length,1)
slowCalls[0].resolve(new Response('obsolete'))
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(slowCalls.length,2)
slowCalls[1].resolve(new Response('fresh'))
assert.equal(await (await fresh).text(),'fresh')
// Caller cancellation removes queued work and preserves the running slot
// until the transport actually settles.
const signalCalls=[]
const limited=createReadCoalescer((url,options)=>new Promise(resolve=>{
  signalCalls.push({url,options,resolve})
}),1,1)
const runningController=new AbortController(), queuedController=new AbortController()
const running=limited.read(url+'/running',{signal:runningController.signal})
const waiting=limited.read(url+'/waiting',{signal:queuedController.signal})
const cancelled=Promise.all([assert.rejects(running,{name:'AbortError'}),assert.rejects(waiting,{name:'AbortError'})])
await Promise.resolve()
queuedController.abort();runningController.abort()
await cancelled
assert.equal(signalCalls[0].options.signal.aborted,true)
const replacement=limited.read(url+'/replacement',{signal:new AbortController().signal})
await Promise.resolve()
assert.equal(signalCalls.length,1)
signalCalls[0].resolve(new Response('obsolete'))
await new Promise(resolve=>setTimeout(resolve,0))
assert.equal(signalCalls.length,2)
assert.equal(signalCalls[1].url,url+'/replacement')
signalCalls[1].resolve(new Response('replacement'))
assert.equal(await (await replacement).text(),'replacement')
console.log('Snapshot read coalescing OK')

// Identical requests within one navigation scope share a transport, while
// another scope remains independently cancellable.
const scopedCalls=[]
const scoped=createReadCoalescer((url,options)=>new Promise(resolve=>scopedCalls.push({url,options,resolve})))
const scopeA=new AbortController(),scopeB=new AbortController()
const sa=scoped.read(url,{signal:scopeA.signal}),sa2=scoped.read(url,{signal:scopeA.signal})
const sb=scoped.read(url,{signal:scopeB.signal})
await Promise.resolve()
assert.equal(scopedCalls.length,2)
const cancelledScope=Promise.all([assert.rejects(sa,{name:'AbortError'}),assert.rejects(sa2,{name:'AbortError'})])
scopeA.abort();await cancelledScope
assert.equal(scopedCalls[1].options.signal.aborted,false)
scopedCalls[0].resolve(new Response('obsolete'));scopedCalls[1].resolve(new Response('current'))
assert.equal(await (await sb).text(),'current')

// Timed-out queued and active reads reject even if the transport ignores abort.
// The active slot remains occupied until that transport actually settles.
const timeoutCalls=[]
const timed=createReadCoalescer((url,options)=>new Promise(resolve=>timeoutCalls.push({url,options,resolve})),1,1,15)
const timedActive=timed.read(url+'/timeout-active'),timedQueued=timed.read(url+'/timeout-queued')
await Promise.all([assert.rejects(timedActive,{name:'TimeoutError'}),assert.rejects(timedQueued,{name:'TimeoutError'})])
assert.equal(timeoutCalls.length,1)
assert.equal(timeoutCalls[0].options.signal.aborted,true)
timeoutCalls[0].resolve(new Response('late'))
assert.throws(()=>createReadCoalescer(undefined,1,1,-1),RangeError)
