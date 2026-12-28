import assert from 'node:assert/strict'
import {buildHierarchy,parseSlice,sliceValue,tickToX,checkpointMarkers,buildLanes,decimateChanges,snapshotState} from '../viewer/features/waveform/waveform-analysis.mjs'
import {createWaveRenderCache} from '../viewer/rendering/wave-pixels.mjs'

const h=buildHierarchy([{id:1,name:'top.u.clk'},{id:2,name:'top.u.d'},{id:3,name:'top.rst'},{id:4,name:'solo'}])
assert.equal([...h.children.keys()].join(),'top')
assert.equal(h.signals[0].leaf,'solo')
assert.equal(h.children.get('top').children.get('u').signals.length,2)
assert.equal(h.children.get('top').children.get('u').path,'top.u')

assert.deepEqual(parseSlice('[7:4]',8),{hi:7,lo:4})
assert.deepEqual(parseSlice('[3]',4),{hi:3,lo:3})
for(const bad of ['[8:0]','[2:5]','7:4','[a]','',null])assert.equal(parseSlice(bad,8),null)

const s=parseSlice('[3:2]',4)
assert.equal(sliceValue('1010',4,s),'10')
assert.equal(sliceValue('10',4,s),'00')
assert.equal(sliceValue('x',4,s),'xx')
assert.equal(sliceValue('1x10',4,s),'1x')
assert.equal(sliceValue(null,4,s),null)
assert.equal(sliceValue('10101',4,s),null)
assert.equal(sliceValue('12',4,s),null)

assert.equal(tickToX(0n,0n,100n,10),0)
assert.equal(tickToX(100n,0n,100n,10),9)
assert.equal(tickToX(101n,0n,100n,10),null)
assert.equal(tickToX(5n,5n,5n,10),0)
const big=9223372036854775700n
assert.equal(tickToX(big+5n,big,big+10n,10),5)

const m=checkpointMarkers([{id:'a',tick:'50'},{id:'b'},{id:'c',tick:'500'},{id:'d',tick:'-1'}],0n,100n,10)
assert.deepEqual(m.placed.map(p=>[p.id,p.x]),[['a',5]])
assert.deepEqual(m.unplaced.map(p=>[p.id,p.reason]),[['b','unknown'],['c','range'],['d','unknown']])

const lanes=buildLanes([{id:1,name:'a'}],[{id:'e1',name:'exp'}])
assert.deepEqual(lanes.map(l=>l.kind),['recorded','expected'])
assert.equal(lanes[1].verdict,'unknown')
assert.equal(lanes[0].verdict,undefined)
// Decimation keeps "changed" for dense buckets and returns raw events at detail zoom.
const dense=[['0','0'],['1','1'],['2','0'],['3','1'],['500','1']]
const agg=decimateChanges(dense,0n,1000n,10)
assert.equal(agg.mode,'aggregated')
assert.deepEqual(agg.items.map(i=>[i.x,i.changed===true,i.count??1]),[[0,true,4],[5,false,1]])
assert.equal(agg.items[0].value,null)
const raw=decimateChanges(dense,0n,5n,10)
assert.equal(raw.mode,'raw')
assert.equal(raw.items.length,4)
assert.deepEqual(decimateChanges(dense,2000n,3000n,10).items,[])
assert.equal(decimateChanges(dense,10n,0n,10).items.length,0)
const win=decimateChanges(dense,2n,3n,10)
assert.deepEqual(win.items.map(i=>i.tick),['2','3'])

// Snapshot/profile mismatch or missing ids are never shown as current.
const cur={snapshotId:'S1',profileId:'default'}
assert.equal(snapshotState({...cur},cur),'current')
assert.equal(snapshotState({...cur,profileId:'other'},cur),'stale')
assert.equal(snapshotState({...cur,snapshotId:'S0'},cur),'stale')
assert.equal(snapshotState({snapshotId:'S1'},cur),'unknown')
assert.equal(snapshotState(null,cur),'unknown')

// Expected lane never carries a confirmed verdict from the GUI helper.
for(const l of buildLanes([],[{id:'e',name:'x'}]))assert.notEqual(l.verdict,'match')

// Real render path (wave-pixels): a dense pixel keeps its changes; a quiet signal gets no marks.
const renderSignal=createWaveRenderCache()
const burst=Array.from({length:20},(_,i)=>[String(i+1),i%2===0?'1':'0'])
const busy=renderSignal({initial:'0',changes:[...burst,['900','1']]},0n,1000n,4).buckets
assert.deepEqual(busy.map(b=>[b.x,b.count,b.min!==b.max]),[[0,20,true],[3,1,true]])
const quiet=renderSignal({initial:'1',changes:[]},0n,1000n,4)
assert.equal(quiet.buckets,null)
assert.equal(quiet.events.length,2)
console.log('Waveform analysis helpers: PASS')
