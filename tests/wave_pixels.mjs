import assert from 'node:assert/strict'
import {wavePixels,createWaveRenderCache} from '../viewer/rendering/wave-pixels.mjs'

const events=[['0','0'],['11','1'],['12','0'],['13','x'],['14','0'],['75','1'],['100',null]]
const pixels=wavePixels(events,0n,100n,10)
assert.deepEqual(pixels.map(p=>[p.x,p.count,p.min,p.max,p.unknown,p.last]),[
  [1,4,0n,1n,true,'0'],[7,1,0n,1n,false,'1']
])
const large=9223372036854775700n
assert.equal(wavePixels([[String(large),'00'],[String(large+1n),'11'],[String(large+10n),null]],
  large,large+10n,10)[0].x,1)
assert.deepEqual(wavePixels(events,0n,0n,10),[])
const wide='1'+'0'.repeat(4095)
const vector=wavePixels([['0','0000'],['1',wide],['2','0011'],['3','x'],['4','0001'],['100',null]],
  0n,100n,1)[0]
assert.equal(vector.min,0n)
assert.equal(vector.max,1n<<4095n)
assert.equal(vector.unknown,true)
assert.equal(vector.last,'0001')
const render=createWaveRenderCache()
const signal={initial:'0',changes:Array.from({length:100},(_,i)=>[String(i),String(i%2)])}
const first=render(signal,0n,100n,20), eventsRef=first.events, bucketsRef=first.buckets
assert.equal(render(signal,0n,100n,20).buckets,bucketsRef)
assert.equal(render(signal,0n,100n,30).events,eventsRef)
assert.notEqual(render(signal,0n,100n,30).buckets,bucketsRef)
assert.notEqual(render(signal,1n,100n,30).events,eventsRef)
console.log('Wave pixel aggregation: PASS')
