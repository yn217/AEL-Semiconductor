import assert from 'node:assert/strict'
import {readTimingSource} from '../viewer/features/waveform/timing-source.mjs'

const file={id:'ART-TIMING',hash:'a'.repeat(64),lines:193}
const calls=[]
const result=await readTimingSource(file,{fetchPage:async url=>{
  calls.push(url)
  return {ok:true,json:async()=>url.endsWith('/1')?Array(192).fill('界'):['last']}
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
{
  const pending=new Map()
  let active=0,peak=0
  const result=readTimingSource({...file,lines:769},{fetchPage:async url=>{
    const first=Number(url.split('/').at(-1))
    active++;peak=Math.max(peak,active)
    await new Promise(resolve=>pending.set(first,resolve))
    active--
    return {ok:true,json:async()=>Array(first===769?1:192).fill(String(first))}
  }})
  assert.deepEqual([...pending.keys()],[1,193,385,577])
  pending.get(577)()
  await new Promise(resolve=>setTimeout(resolve,0))
  assert.ok(pending.has(769))
  for(const first of [769,385,193,1])pending.get(first)()
  const lines=(await result).trimEnd().split('\n')
  assert.equal(lines.length,769)
  assert.deepEqual([lines[0],lines[192],lines[384],lines[576],lines[768]],['1','193','385','577','769'])
  assert.equal(peak,4)
}
await assert.rejects(readTimingSource(file,{fetchPage:async()=>({ok:true,json:async()=>['short']})}))
console.log('Timing source checks passed')
