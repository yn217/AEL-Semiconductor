import assert from 'node:assert/strict'
import {prepareSvAnalysis,analyzeSvCooperatively} from '../viewer/rendering/sv-lex-jobs.mjs'
import {svWindowAnalysis} from '../viewer/rendering/sv-lex.mjs'

const rows=Array.from({length:200},()=>('assign logic x = 1; ').repeat(20))
let terminated=0
function worker(){return {postMessage({rows,initial}){queueMicrotask(()=>this.onmessage({data:{analysis:svWindowAnalysis(rows,initial)}}))},
  terminate(){terminated++}}}
assert.deepEqual(await prepareSvAnalysis(rows,{block:true},null,worker),svWindowAnalysis(rows,{block:true}))
assert.equal(terminated,1)
const controller=new AbortController()
const pending=prepareSvAnalysis(rows,{},controller.signal,()=>({postMessage(){},terminate(){terminated++}}))
controller.abort()
await assert.rejects(pending,{name:'AbortError'})
assert.equal(terminated,2)
assert.deepEqual(await prepareSvAnalysis(rows,{},null,()=>{throw Error('unavailable')}),svWindowAnalysis(rows))
const crossing=Array.from({length:400},(_,i)=>['/* open','comment','close */ assign x = 1;','"continued\\','end"'][i%5])
let yields=0
assert.deepEqual(await analyzeSvCooperatively(crossing,{block:true},null,async()=>{yields++}),
  svWindowAnalysis(crossing,{block:true}))
assert.ok(yields>=3)
const cancel=new AbortController()
await assert.rejects(analyzeSvCooperatively(crossing,{},cancel.signal,async()=>cancel.abort()),{name:'AbortError'})
const fallbackCancel=new AbortController()
const fallback=prepareSvAnalysis(rows,{},fallbackCancel.signal,()=>{throw Error('unavailable')})
fallbackCancel.abort()
await assert.rejects(fallback,{name:'AbortError'})
