import assert from 'node:assert/strict'
import {wavePixels,createWaveRenderCache} from '../viewer/rendering/wave-pixels.mjs'
import {signalEvents,signalEventWindow,signalEventPreview} from '../viewer/features/waveform/waveform-values.mjs'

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
// Dense windows retain only the initial value and pixel summaries.
const dense=render(signal,0n,100n,10)
assert.equal(dense.events.length,1)
assert.deepEqual(dense.buckets,wavePixels(signalEvents(signal,0n,100n),0n,100n,10))
const sparse=render(signal,0n,100n,200)
assert.deepEqual(sparse.events,signalEvents(signal,0n,100n))
assert.equal(sparse.buckets,null)
const panCache=createWaveRenderCache()
const original=panCache(signal,0n,100n,20)
panCache(signal,1n,101n,20)
assert.equal(panCache(signal,0n,100n,20),original)
panCache(signal,2n,102n,20)
panCache(signal,3n,103n,20)
assert.equal(panCache(signal,0n,100n,20),original)
const clipped={initial:'x',validBefore:'5',changes:[['2','1'],['5','0'],['6','1']]}
assert.deepEqual(signalEvents(clipped,1n,9n),[['1','x'],['2','1'],['5',null],['9',null]])
assert.equal(signalEventWindow(clipped,6n,9n).count,0)
assert.deepEqual(signalEvents(clipped,6n,9n),[['6',null],['9',null]])
for(const fixture of [signal,clipped])for(const limit of [0,1,2,20,200]){
  const all=signalEvents(fixture,0n,100n),preview=signalEventPreview(fixture,0n,100n,limit)
  assert.equal(preview.eventCount,all.length)
  assert.deepEqual(preview.events,all.slice(0,limit))
}
const denseSignal={initial:'0',validBefore:'4200',changes:Array.from({length:4500},(_,i)=>
  [String(Math.floor(i/2)),['0','0','1','x','101','001'][i%6]])}
const indexed=createWaveRenderCache()
for(const [start,end,width] of [[0n,2300n,2],[10n,2200n,3],[128n,1024n,1],[200n,2100n,4]]){
  assert.deepEqual(indexed(denseSignal,start,end,width).buckets,
    wavePixels(signalEvents(denseSignal,start,end),start,end,width))
}
const huge={initial:'0',changes:Array.from({length:20000},(_,i)=>[String(i),String(i%2)])}
const asyncRender=createWaveRenderCache()
let obsolete=false
assert.equal(asyncRender.tryRender(huge,0n,20000n,10,()=>{obsolete=true}),null)
await new Promise((resolve,reject)=>{
  assert.equal(asyncRender.tryRender(huge,1n,20000n,10,failed=>failed?reject(Error('aggregation failed')):resolve()),null)
})
assert.equal(obsolete,false)
assert.deepEqual(asyncRender.tryRender(huge,1n,20000n,10).buckets,
  wavePixels(signalEvents(huge,1n,20000n),1n,20000n,10))
// Scrolling cancels both queued and running reductions. A retained lane
// completes, and cancelled lanes never publish a result.
const lanes=Array.from({length:9},()=>({...huge})), viewportCache=createWaveRenderCache()
const published=[]
await new Promise((resolve,reject)=>{
  for(const lane of lanes)assert.equal(viewportCache.tryRender(lane,0n,20000n,10,failed=>{
    if(failed){reject(Error('viewport reduction failed'));return}
    published.push(lane)
    if(lane===lanes[8])resolve()
  }),null)
  viewportCache.retainVisible([lanes[8]])
  assert.equal(viewportCache.tryRender(lanes[8],0n,20000n,10),null)
})
assert.deepEqual(published,[lanes[8]])
assert.deepEqual(viewportCache.tryRender(lanes[8],0n,20000n,10).buckets,
  wavePixels(signalEvents(huge,0n,20000n),0n,20000n,10))
assert.equal(viewportCache.tryRender(lanes[0],0n,20000n,10),null)
viewportCache.retainVisible([])
console.log('Wave pixel aggregation: PASS')
