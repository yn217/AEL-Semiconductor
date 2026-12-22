import assert from 'node:assert/strict'
import {readSourcePages} from '../viewer/features/spec-rtl/source-window.mjs'

let active=0,peak=0
const result=await readSourcePages(1,10000,10,3,null,async(first,last)=>{
  peak=Math.max(peak,++active)
  await new Promise(done=>setImmediate(done))
  active--
  return [first,last]
})
assert.equal(peak,3)
assert.equal(result.length,1000)
assert.deepEqual(result[0],[1,10])
assert.deepEqual(result.at(-1),[9991,10000])
const controller=new AbortController(),started=[]
await assert.rejects(readSourcePages(1,10000,10,3,controller.signal,async first=>{
  started.push(first)
  controller.abort()
  await Promise.resolve()
  return first
}),{name:'AbortError'})
assert.deepEqual(started,[1])
const failed=[]
await assert.rejects(readSourcePages(1,10000,10,3,null,async first=>{
  failed.push(first)
  if(first===1)throw Error('unavailable')
  return first
}),/unavailable/)
assert.deepEqual(failed,[1,11,21],'no further pages start after the failure is observed')
assert.deepEqual(await readSourcePages(5,4,10,3,null,()=>assert.fail()),[])
console.log('Bounded source pages passed')
