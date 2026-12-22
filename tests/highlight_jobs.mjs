import assert from 'node:assert/strict'
import {createHighlightJobs,buildHighlightCooperatively,packHighlightCooperatively} from '../viewer/rendering/highlight-jobs.mjs'
import {buildPackedHighlight,buildHighlightIndex,columnHighlights} from '../viewer/rendering/span-index.js'

// The transferred representation must paint the same union as the object index.
const spans=[{startLine:1,startColumn:3,endLine:3,endColumn:2},
  {startLine:2,startColumn:1,endLine:2,endColumn:7},
  {startLine:3,startColumn:4,endLine:3,endColumn:9}]
const coordinates=Float64Array.from(spans.flatMap(s=>[s.startLine,s.startColumn,s.endLine,s.endColumn]))
const packedIndex=buildPackedHighlight('A',coordinates)
const objectIndex=buildHighlightIndex('A',spans.map(span=>({snapshot:{span}})))
function painted(index,line){
  return Array.from({length:12},(_,i)=>columnHighlights(index,line,i+1,i+2).length>0)
}
for(let line=1;line<=4;line++)assert.deepEqual(painted(packedIndex,line),painted(objectIndex,line))

const workers=[]
class WorkerStub {
  constructor(){workers.push(this)}
  postMessage(data){this.sent=data}
  terminate(){this.terminated=true}
  complete(index){this.onmessage?.({data:{ticket:this.sent.ticket,index}})}
}
const jobs=createHighlightJobs(()=>new WorkerStub())
const packedJob=jobs.run('spec','SPEC',[{snapshot:{span:{startLine:2,startColumn:3,endLine:4,endColumn:5}}}],'packed')
assert.deepEqual([...workers[0].sent.packed],[2,3,4,5])
assert.equal(workers[0].sent.spans,undefined)
workers[0].complete('packed')
assert.equal(await packedJob,'packed')
const first=jobs.run('rtl','ART',[],'a')
workers[1].complete('one')
assert.equal(await first,'one')
const second=jobs.run('rtl','ART',[],'b')
assert.equal(workers.length,2)
const cancelled=assert.rejects(second,{name:'AbortError'})
const third=jobs.run('rtl','ART',[],'c')
await cancelled
assert.equal(workers[1].terminated,true)
assert.equal(workers.length,3)
workers[2].complete('three')
assert.equal(await third,'three')
const other=jobs.run('spec','SPEC',[],'d')
const closed=assert.rejects(other,{name:'AbortError'})
jobs.close()
await closed
assert.ok(workers.every(worker=>worker.terminated))
console.log('highlight worker reuse and cancellation OK')
// Unsorted overlapping spans cross chunk boundaries in the fallback.
const dense=Float64Array.from(Array.from({length:12000},(_,i)=>{
  const line=(i*7919)%5000+1
  return [line,1,line,3]
}).flat())
let packTurns=0
const packedCopy=await packHighlightCooperatively(null,{spans:dense},new AbortController().signal,
  async()=>{packTurns++})
assert.deepEqual(packedCopy,dense)
assert.notEqual(packedCopy.buffer,dense.buffer)
assert.equal(packTurns,2)
const packingAbort=new AbortController()
await assert.rejects(packHighlightCooperatively(null,{spans:dense},packingAbort.signal,
  async()=>packingAbort.abort()),{name:'AbortError'})
const packingWorkers=[]
const packingJobs=createHighlightJobs(()=>{const w=new WorkerStub();packingWorkers.push(w);return w})
const superseded=packingJobs.run('spec','A',null,'old',{spans:dense})
const supersededCheck=assert.rejects(superseded,{name:'AbortError'})
packingJobs.cancel('spec')
await supersededCheck
await new Promise(resolve=>setTimeout(resolve,10))
assert.equal(packingWorkers[0].sent,undefined)
assert.equal(packingWorkers[0].terminated,true)
let turns=0
const ordered=new Float64Array(20000*4)
for(let i=0;i<20000;i++)ordered.set([i+1,2,i+1,4],i*4)
let orderedTurns=0
assert.deepEqual(await buildHighlightCooperatively('A',null,{spans:ordered},new AbortController().signal,
  async()=>{orderedTurns++}),buildPackedHighlight('A',ordered))
assert.ok(orderedTurns>0)
const reversed=new Float64Array(ordered.length)
for(let i=0;i<20000;i++)reversed.set(ordered.subarray((19999-i)*4,(20000-i)*4),i*4)
assert.deepEqual(await buildHighlightCooperatively('A',null,{spans:reversed},new AbortController().signal,
  async()=>{}),buildPackedHighlight('A',reversed))
// Touching descending spans must still be merged.
const touching=Float64Array.from([2,1,2,4,1,1,2,1])
assert.deepEqual(await buildHighlightCooperatively('A',null,{spans:touching},new AbortController().signal,
  async()=>{}),buildPackedHighlight('A',touching))
const orderedAbort=new AbortController()
await assert.rejects(buildHighlightCooperatively('A',null,{spans:ordered},orderedAbort.signal,
  async()=>orderedAbort.abort()),{name:'AbortError'})
const fallbackIndex=await buildHighlightCooperatively('A',null,{spans:dense},new AbortController().signal,async()=>{turns++})
assert.deepEqual(fallbackIndex,buildPackedHighlight('A',dense))
assert.ok(turns>3)
const unavailable=createHighlightJobs(()=>{throw Error('Worker unavailable')})
const fallbackJob=unavailable.run('rtl','A',null,'owner',{spans:dense})
assert.deepEqual(await fallbackJob,fallbackIndex)
const cancelledFallback=unavailable.run('rtl','A',null,'owner',{spans:dense})
const rejected=assert.rejects(cancelledFallback,{name:'AbortError'})
unavailable.cancel('rtl')
await rejected
const failingWorkers=[]
const recovering=createHighlightJobs(()=>{
  const worker={postMessage(message,transfer){
    this.sent=structuredClone(message,{transfer})
  },terminate(){this.terminated=true}}
  failingWorkers.push(worker);return worker
})
const recovered=recovering.run('rtl','A',null,'owner',{spans:dense})
failingWorkers[0].onerror()
assert.deepEqual(await recovered,fallbackIndex)
assert.equal(failingWorkers[0].terminated,true)
assert.equal(dense.length,12000*4)
const cancelledRecovery=recovering.run('rtl','A',null,'owner',{spans:dense})
failingWorkers[1].onerror()
const stopped=assert.rejects(cancelledRecovery,{name:'AbortError'})
recovering.cancel('rtl')
await stopped
