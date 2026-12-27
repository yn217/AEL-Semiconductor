import assert from 'node:assert/strict'
import {pollAnalysis} from '../viewer/components/analysis-poll.mjs'
let calls=0;const waits=[]
const result=await pollAnalysis(async()=>({state:++calls===3?'ready':'running'}),{
  wait:async ms=>waits.push(ms)})
assert.equal(result.state,'ready');assert.deepEqual(waits,[400,800])
let current=true
assert.equal(await pollAnalysis(async()=>({state:'running'}),{
  isCurrent:()=>current,wait:async()=>{current=false}}),null)
const controller=new AbortController();controller.abort()
await assert.rejects(pollAnalysis(async()=>({state:'ready'}),{signal:controller.signal}))
await assert.rejects(pollAnalysis(async()=>({state:'busy'}),{wait:async()=>{}}),/解析待ち/)
console.log('analysis polling OK')
