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
const e=reads.read(url,{signal:controller.signal})
await Promise.resolve()
assert.equal(calls.length,4)
const native=calls.find(call=>call.options.signal===controller.signal)
assert.ok(native)
const rejected=Promise.all([assert.rejects(c,{name:'AbortError'}),assert.rejects(d,{name:'AbortError'})])
reads.clear()
await rejected
assert.ok(calls.some(call=>call.options.signal.aborted))
native.resolve(new Response('ok'))
await e
console.log('Snapshot read coalescing OK')
