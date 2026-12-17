import assert from 'node:assert/strict'
import {prepareSvAnalysis} from '../viewer/sv-lex-jobs.mjs'
import {svWindowAnalysis} from '../viewer/sv-lex.mjs'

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
