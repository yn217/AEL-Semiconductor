import assert from 'node:assert/strict'
import {createSourcePreviewLoader} from '../viewer/features/spec-rtl/source-window.mjs'

let calls=0, finish, transport
const loader=createSourcePreviewLoader((url,signal)=>{
  calls++;transport=signal
  return new Promise((resolve,reject)=>{
    finish=()=>resolve({rows:[url],truncated:[3]})
    signal.addEventListener('abort',()=>reject(signal.reason),{once:true})
  })
},{maxPages:1})
const first=new AbortController(), second=new AbortController()
const a=loader.read('a',first.signal), b=loader.read('a',second.signal)
first.abort()
await assert.rejects(a,{name:'AbortError'})
assert.equal(transport.aborted,false)
finish()
assert.deepEqual(await b,{rows:['a'],truncated:[3]})
assert.deepEqual(await loader.read('a'),{rows:['a'],truncated:[3]})
assert.equal(calls,1)
const c=loader.read('b');finish();await c
const d=loader.read('a');finish();await d
assert.equal(calls,3)
const cancel=new AbortController(), e=loader.read('c',cancel.signal)
cancel.abort();await assert.rejects(e,{name:'AbortError'})
assert.equal(transport.aborted,true)
console.log('Source preview sharing: PASS')
