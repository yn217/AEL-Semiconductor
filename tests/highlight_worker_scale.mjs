// Opt-in: node tests/highlight_worker_scale.mjs [count]
import {Worker} from 'node:worker_threads'
import {performance} from 'node:perf_hooks'
import {visibleHighlights} from '../viewer/rendering/span-index.js'

const count=Number(process.argv[2]||100000)
if(!Number.isSafeInteger(count)||count<1||count>5000000)throw Error('Invalid count')
const coordinates=new Float64Array(count*4)
for(let i=0;i<count;i++) {
  coordinates[i*4]=i+1;coordinates[i*4+1]=3
  coordinates[i*4+2]=i+1;coordinates[i*4+3]=12
}
const url=new URL('../viewer/workers/highlight-worker.js',import.meta.url).href
const shim=`import {parentPort} from 'node:worker_threads';
globalThis.self={postMessage:(m,t)=>parentPort.postMessage(m,t)};
await import(${JSON.stringify(url)});
parentPort.on('message',data=>self.onmessage({data}));`
const worker=new Worker(new URL('data:text/javascript,'+encodeURIComponent(shim)))
let last=performance.now(),maxDelay=0
const heartbeat=setInterval(()=>{
  const now=performance.now()
  maxDelay=Math.max(maxDelay,now-last)
  last=now
},10)
const start=performance.now(),heapBefore=process.memoryUsage().heapUsed
try {
  const result=await new Promise((resolve,reject)=>{
    worker.once('message',resolve);worker.once('error',reject)
    worker.postMessage({ticket:1,artifact:'RTL',packed:coordinates},[coordinates.buffer])
  })
  if(result.error)throw Error(result.error)
  if(!visibleHighlights(result.index,count,20).length)throw Error('Missing final span')
  console.log(JSON.stringify({spans:count,totalMs:+(performance.now()-start).toFixed(2),
    maxHeartbeatIntervalMs:+maxDelay.toFixed(2),mainHeapDelta:process.memoryUsage().heapUsed-heapBefore,
    merged:result.index.packed.length/4}))
} finally {
  clearInterval(heartbeat)
  await worker.terminate()
}
