import assert from 'node:assert/strict'
import {createSvAnalysisPool} from '../viewer/rendering/sv-lex-jobs.mjs'
import {svWindowAnalysis} from '../viewer/rendering/sv-lex.mjs'

const rows=Array.from({length:200},()=>('assign logic x = 1; ').repeat(20))
let created=0,terminated=0,hold=false
const pool=createSvAnalysisPool(()=>{
  created++
  return {postMessage({rows,initial}){
    if(!hold)queueMicrotask(()=>this.onmessage?.({data:{analysis:svWindowAnalysis(rows,initial)}}))
  },terminate(){terminated++}}
},1)

assert.deepEqual(await pool.prepare(rows,{}),svWindowAnalysis(rows))
assert.deepEqual(await pool.prepare(rows,{block:true}),svWindowAnalysis(rows,{block:true}))
assert.equal(created,1)
assert.equal(terminated,0)

hold=true
const controller=new AbortController()
const cancelled=pool.prepare(rows,{},controller.signal)
controller.abort()
await assert.rejects(cancelled,{name:'AbortError'})
assert.equal(terminated,1)
hold=false
await pool.prepare(rows,{})
assert.equal(created,2)
pool.dispose()
assert.equal(terminated,2)
console.log('SV worker pool reuse, cancellation and disposal: PASS')
