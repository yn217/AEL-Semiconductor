// CPU-only trace resolution benchmark for repeated viewport visits.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {createTraceResolutionCache,createTraceSourceIndex,traceEndpointGroups} from '../viewer/rendering/trace-edges.mjs'

const count=Number(process.argv[2]||50000)
if(!Number.isSafeInteger(count)||count<32||count>1000000)throw Error('Expected 32..1000000 targets')
const source={id:'S',artifact:'SPEC',valid:true,snapshot:{span:{startLine:1,endLine:1}}}
const owner={id:'REQ',sourceAnchors:['S']}
const lookup=id=>id==='S'?source:id==='REQ'?owner:null
const targets=Array.from({length:count},(_,i)=>({
  anchor:{id:'D'+i,artifact:'RTL',valid:true,snapshot:{span:{startLine:i+1,endLine:i+1}}},
  refs:[{node:owner,t:{id:'T',reviewState:'approved'}}]
}))
const index=createTraceSourceIndex(lookup)
const windows=Array.from({length:16},(_,i)=>({
  first:Math.floor(i*(count-16)/16)+1,last:Math.floor(i*(count-16)/16)+16
}))
let calls=0
function resolve(window){
  calls++
  return traceEndpointGroups({targets},owner,lookup,{artifact:'RTL',directOnly:true,
    destinationWindow:window,sourceIndex:index})
}
const expected=windows.map(resolve) // Build the shared interval index before timing.
const samples={single:[],lru:[]}, builds={single:[],lru:[]}
for(let sample=0;sample<10;sample++)for(const mode of sample%2?['lru','single']:['single','lru']){
  let lastKey,lastValue
  const cache=createTraceResolutionCache(32), before=calls, start=performance.now()
  for(let i=0;i<1600;i++){
    const key=i%windows.length, build=()=>resolve(windows[key])
    const value=mode==='lru'?cache.get(key,build):
      key===lastKey?lastValue:(lastKey=key,lastValue=build())
    assert.deepEqual(value,expected[key])
  }
  samples[mode].push(performance.now()-start)
  builds[mode].push(calls-before)
}
function summary(values){
  const s=[...values].sort((a,b)=>a-b)
  return {p50Ms:s[4],p95Ms:s[9],maxMs:s[9]}
}
console.log(JSON.stringify({scope:'CPU trace resolution only; DOM, HTTP and painting excluded',
  node:process.version,platform:process.platform,targets:count,windows:16,visitsPerSample:1600,
  single:summary(samples.single),lru:summary(samples.lru),builds},null,2))
