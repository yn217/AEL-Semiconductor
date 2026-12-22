// CPU-only mounted-row grouping benchmark. DOM layout and HTTP are excluded.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {createSourceRowCache,groupSourceRows} from '../viewer/rendering/trace-edges.mjs'

const rows=Number(process.argv[2]||10000), samples=30, calls=10
if(!Number.isSafeInteger(rows)||rows<1||rows>1000000)throw Error('Expected 1..1000000 rows')
const items=Array.from({length:rows},(_,i)=>({dataset:{sourceArtifact:'ART-'+i%4}}))
const pane={querySelectorAll:()=>items}, source={}, cache=createSourceRowCache()
const started=performance.now(), initial=cache.get(source,pane), cold=performance.now()-started
assert.deepEqual([...initial.groups].map(([k,v])=>[k,v.length]),
  [...groupSourceRows(items)].map(([k,v])=>[k,v.length]))
const raw={rebuild:[],reuse:[]}
for(let sample=0;sample<samples;sample++){
  for(const mode of sample%2?['reuse','rebuild']:['rebuild','reuse']){
    const start=performance.now()
    for(let i=0;i<calls;i++){
      const groups=mode==='reuse'?cache.get(source,pane).groups:groupSourceRows(items)
      assert.equal(groups.get('ART-0').length,Math.ceil(rows/4))
    }
    raw[mode].push(performance.now()-start)
  }
}
function summary(values){
  const sorted=[...values].sort((a,b)=>a-b)
  return {p50Ms:sorted[Math.ceil(samples*.5)-1],p95Ms:sorted[Math.ceil(samples*.95)-1],maxMs:sorted.at(-1)}
}
console.log(JSON.stringify({scope:'CPU grouping only; DOM and HTTP excluded',node:process.version,
  platform:process.platform,rows,samples,callsPerSample:calls,coldMs:cold,
  rebuild:summary(raw.rebuild),reuse:summary(raw.reuse)},null,2))
