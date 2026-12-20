import assert from 'node:assert/strict'
import {readTimingSource} from '../viewer/timing-source.mjs'

const file={id:'ART-TIMING',hash:'a'.repeat(64),lines:193}
const calls=[]
const result=await readTimingSource(file,{fetchPage:async url=>{
  calls.push(url)
  return {ok:true,json:async()=>calls.length===1?Array(192).fill('界'):['last']}
}})
assert.equal(calls[1],'/api/lines/ART-TIMING/'+'a'.repeat(64)+'/193')
assert.equal(result,'界\n'.repeat(192)+'last\n')
await assert.rejects(readTimingSource({...file,hash:'invalid'}))
await assert.rejects(readTimingSource(file,{fetchPage:async()=>({ok:false})}))
await assert.rejects(readTimingSource(file,{fetchPage:async()=>({ok:true,json:async()=>[]})}))
await assert.rejects(readTimingSource({...file,lines:1},{fetchPage:async()=>({
  ok:true,json:async()=>['界'.repeat(1500000)]})}))
const controller=new AbortController()
await assert.rejects(readTimingSource(file,{signal:controller.signal,fetchPage:async(_,{signal})=>{
  controller.abort();signal.throwIfAborted()
}}))
console.log('Timing source checks passed')
