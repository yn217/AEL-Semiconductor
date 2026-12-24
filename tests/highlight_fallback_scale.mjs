// Opt-in CPU benchmark. Browser layout and worker transport are excluded.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {buildHighlightCooperatively} from '../viewer/rendering/highlight-jobs.mjs'
import {buildPackedHighlight} from '../viewer/rendering/span-index.js'
import {yieldToEventLoop} from '../viewer/services/cooperative-yield.mjs'

const count=Number(process.argv[2]||100000)
if(!Number.isSafeInteger(count)||count<1||count>1000000)throw Error('Invalid span count')
const results=[]
for(const order of ['ordered','reversed']){
  const spans=new Float64Array(count*4)
  for(let i=0;i<count;i++){
    const line=order==='ordered'?i+1:count-i
    spans.set([line,2,line,4],i*4)
  }
  const expected=buildPackedHighlight('RTL',spans)
  for(const [method,yieldTask] of [['timer',()=>new Promise(resolve=>setTimeout(resolve,0))],
    ['task',yieldToEventLoop]]){
    let yields=0
    const start=performance.now()
    const actual=await buildHighlightCooperatively('RTL',null,{spans},new AbortController().signal,
      ()=>{yields++;return yieldTask()})
    const elapsed=performance.now()-start
    assert.deepEqual(actual,expected)
    results.push({order,method,elapsedMs:+elapsed.toFixed(2),yields,merged:actual.packed.length/4,equivalent:true})
  }
}
console.log(JSON.stringify({scope:'Cooperative CPU fallback only; DOM and workers excluded',
  node:process.version,platform:process.platform,spans:count,results},null,2))
