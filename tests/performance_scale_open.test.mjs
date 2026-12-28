import test from 'node:test'
import assert from 'node:assert/strict'
import {createOpenMeasurement,targetRowPainted} from '../viewer/rendering/open-measurement.mjs'

function harness(){
  let time=0, visible=false
  const frames=[], events=[]
  const tracker=createOpenMeasurement({enabled:()=>true,now:()=>time,frame:f=>frames.push(f),
    emit:(name,detail)=>events.push({name,...detail}),painted:()=>visible,timeoutMs:100})
  return {tracker,events,show:()=>visible=true,step:(ms=16)=>{time+=ms;frames.shift()?.()}}
}

test('open completes only after the target row is painted across frames',()=>{
  const h=harness();h.tracker.start({id:'rtl'},'A',42,10000)
  h.step();assert.equal(h.events.length,1)
  h.show();h.step();assert.equal(h.events.length,1)
  h.step();assert.equal(h.events[1].outcome,'completed');assert.equal(h.events[1].line,42)
  assert.equal(h.events[1].lineCount,10000);assert.equal(h.events[1].elapsedMs,48)
})

test('superseded and timed out requests remain in the record',()=>{
  const h=harness();h.tracker.start({id:'rtl'},'A',1);h.tracker.start({id:'rtl'},'B',2)
  assert.equal(h.events[1].outcome,'superseded')
  h.step(101);h.step();assert.equal(h.events.at(-1).outcome,'timeout')
})

test('a hidden or offscreen row is not a painted target',()=>{
  globalThis.CSS={escape:s=>s}
  const row={getClientRects:()=>[1],getBoundingClientRect:()=>({height:10,top:200,bottom:210})}
  const pane={getClientRects:()=>[1],querySelector:selector=>{assert.match(selector,/data-source-artifact="A"/);return row},
    getBoundingClientRect:()=>({top:0,bottom:100})}
  assert.equal(targetRowPainted(pane,'A',3),false)
  row.getBoundingClientRect=()=>({height:10,top:20,bottom:30})
  assert.equal(targetRowPainted(pane,'A',3),true)
  delete globalThis.CSS
})
