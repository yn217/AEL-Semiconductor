// Synthetic renderer benchmark. No browser or product acceptance claim.
import assert from 'node:assert/strict'
import {performance} from 'node:perf_hooks'
import {createWaveRenderCache,wavePixels} from '../viewer/rendering/wave-pixels.mjs'
import {signalEvents} from '../viewer/features/waveform/waveform-values.mjs'

const count=Number(process.argv[2]||100000)
if(!Number.isSafeInteger(count)||count<10000||count>2000000)throw Error('count must be 10000..2000000')
const signal={initial:'0',changes:Array.from({length:count},(_,i)=>[String(i),String(i%2)])}
const render=createWaveRenderCache(), measurements=[]
for(const [name,start,end] of [['cold',0n,BigInt(count)],['pan',1n,BigInt(count)-1n],
  ['reverse',2n,BigInt(count)-2n]]){
  const begin=performance.now()
  const actual=render(signal,start,end,600).buckets
  const indexedMs=performance.now()-begin
  const referenceStart=performance.now()
  const expected=wavePixels(signalEvents(signal,start,end),start,end,600)
  const referenceMs=performance.now()-referenceStart
  assert.deepEqual(actual,expected)
  measurements.push({name,indexedMs,referenceMs,buckets:actual.length})
}
console.log(JSON.stringify({runtime:process.version,platform:process.platform,count,width:600,
  evidence:'synthetic node CPU only; browser and GPU unmeasured',measurements},null,2))
