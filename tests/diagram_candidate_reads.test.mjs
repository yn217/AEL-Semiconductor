import test from 'node:test'
import assert from 'node:assert/strict'
import {collectCandidateWords} from '../viewer/features/waveform/diagram-wave-candidates.mjs'

const files=[{id:'F',artifactKind:'rtl',hash:'abc'}]
const anchors=Array.from({length:8},(_,i)=>({artifactId:'F',span:{startLine:i+1,startColumn:1,endLine:i+1,endColumn:5}}))
test('bounded reads retain source order despite out-of-order responses',async()=>{
  let active=0,peak=0
  const read=async path=>{
    const line=Number(path.split('/')[5])
    peak=Math.max(peak,++active)
    await new Promise(resolve=>setTimeout(resolve,(9-line)*2))
    active--
    return {ok:true,json:async()=>({text:'signal_'+line})}
  }
  const words=await collectCandidateWords(anchors,files,read,new AbortController().signal)
  assert.equal(peak,3)
  assert.deepEqual(words,anchors.map((_,i)=>'signal_'+(i+1)))
})
test('cancelled reads do not start further work or return stale candidates',async()=>{
  const controller=new AbortController()
  let calls=0
  const words=await collectCandidateWords(anchors,files,async()=>{
    calls++;controller.abort()
    return {ok:true,json:async()=>({text:'stale'})}
  },controller.signal)
  assert.equal(calls,1)
  assert.deepEqual(words,[])
})

