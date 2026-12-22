import assert from 'node:assert/strict'
import {Worker} from 'node:worker_threads'
import {buildHighlightIndex,buildPackedHighlight,visibleHighlights,columnHighlights,anchorsAt,highlightLinesInWindow} from '../viewer/rendering/span-index.js'

const boundary={startLine:2,startColumn:3,endLine:4,endColumn:1}
const boundaryObjects=buildHighlightIndex('A',[{snapshot:{span:boundary}}])
const boundaryPacked=buildPackedHighlight('A',Float64Array.from([2,3,4,1]))
assert.equal(anchorsAt(boundaryObjects,4).length,0)
for(const index of [boundaryObjects,boundaryPacked]){
  assert.equal(visibleHighlights(index,4,10).length,0)
  assert.deepEqual([...highlightLinesInWindow(index,2,4)],[2,3])
}

const sorted=Float64Array.of(1,2,1,5,2,1,2,4,4,3,5,2)
assert.equal(buildPackedHighlight('RTL',sorted).packed,sorted)
const touching=Float64Array.of(2,1,2,4,1,2,1,5,1,5,1,8)
assert.deepEqual([...buildPackedHighlight('RTL',touching).packed],[1,2,1,8,2,1,2,4])

const workerUrl=new URL('../viewer/workers/highlight-worker.js',import.meta.url).href
const shim=`import {parentPort} from 'node:worker_threads';
globalThis.self={postMessage:(message,transfer)=>parentPort.postMessage(message,transfer)};
await import(${JSON.stringify(workerUrl)});
parentPort.on('message',data=>self.onmessage({data}));`
const worker=new Worker(new URL('data:text/javascript,'+encodeURIComponent(shim)))
const spans=Array.from({length:6000},(_,i)=>({
  startLine:1+i%200,startColumn:1+i%17,
  endLine:1+i%200+(i%7===0?2:0),endColumn:20+i%23
}))
try {
  const result=await new Promise((resolve,reject)=>{
    worker.once('message',resolve)
    worker.once('error',reject)
    worker.postMessage({ticket:1,artifact:'RTL',spans})
  })
  assert.equal(result.error,undefined)
  const local=buildHighlightIndex('RTL',spans.map(span=>({snapshot:{span}})))
  for(const line of [1,2,50,199,200,202,300]) {
    assert.deepEqual(visibleHighlights(result.index,line,80),visibleHighlights(local,line,80))
    assert.deepEqual(columnHighlights(result.index,line,5,15),columnHighlights(local,line,5,15))
  }
  const packed=Float64Array.from(spans.flatMap(s=>[s.startLine,s.startColumn,s.endLine,s.endColumn]))
  const packedResult=await new Promise((resolve,reject)=>{
    worker.once('message',resolve)
    worker.once('error',reject)
    worker.postMessage({ticket:2,artifact:'RTL',packed},[packed.buffer])
  })
  assert.equal(packed.byteLength,0)
  assert.equal(packedResult.error,undefined)
  for(const line of [1,50,200,202])
    assert.deepEqual(visibleHighlights(packedResult.index,line,80),visibleHighlights(local,line,80))
  console.log('Highlight worker: PASS')
} finally {
  await worker.terminate()
}
