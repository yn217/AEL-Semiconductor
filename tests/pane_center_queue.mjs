import assert from 'node:assert/strict'
import {createPaneCenterQueue,contextScrollDelta,cancelCenterOnUserInput} from '../viewer/features/spec-rtl/source-window.mjs'

const bounds={top:0,bottom:200}
assert.equal(contextScrollDelta({top:45,bottom:65},bounds,20,3),-35)
assert.equal(contextScrollDelta({top:155,bottom:175},bounds,20,3),35)
assert.equal(contextScrollDelta({top:80,bottom:100},bounds,20,3),0)
assert.equal(contextScrollDelta({top:25,bottom:45},{top:0,bottom:60},20,15),-5)

let frame, scheduled=0
const events=[]
const center=createPaneCenterQueue(callback=>{frame=callback;scheduled++})
function pane(name){
  let scroll=0
  return {
    contains:row=>row.name===name,
    getBoundingClientRect(){events.push('read '+name);return {top:0,bottom:100}},
    get scrollTop(){return scroll},
    set scrollTop(value){events.push('write '+name);scroll=value}
  }
}
const row=name=>({name,getBoundingClientRect:()=>({top:150,bottom:170})})
const a=pane('a'), b=pane('b'), stale=pane('stale')
center(a,row('a'),false)
center(a,row('a'),false)
center(b,row('b'),false)
center(stale,row('stale'),false,()=>false)
assert.equal(scheduled,1)
frame()
assert.deepEqual(events,['read a','read b','write a','write b'])
assert.equal(a.scrollTop,110)
assert.equal(stale.scrollTop,0)
const canceled=pane('canceled')
center(canceled,row('canceled'),false)
center.cancel(canceled)
frame()
assert.equal(canceled.scrollTop,0)
const input=Object.assign(new EventTarget(),pane('input'))
const unbind=cancelCenterOnUserInput(input,center)
for(const type of ['wheel','touchstart','pointerdown']){
  center(input,row('input'),false)
  input.dispatchEvent(new Event(type))
  frame()
  assert.equal(input.scrollTop,0)
}
center(input,row('input'),false)
input.dispatchEvent(Object.assign(new Event('keydown'),{key:'PageDown'}))
frame()
assert.equal(input.scrollTop,0)
unbind()
center(input,row('input'),false)
input.dispatchEvent(new Event('wheel'))
frame()
assert.equal(input.scrollTop,110)
const wide={
  scrollTop:0,scrollLeft:0,
  contains:()=>true,
  getBoundingClientRect:()=>({top:0,bottom:100,left:0,right:300})
}
center(wide,{
  classList:{contains:()=>true},
  getBoundingClientRect:()=>({top:10,bottom:30}),
  querySelector:()=>({getBoundingClientRect:()=>({left:450,right:510})})
},false)
frame()
assert.equal(wide.scrollTop,0)
assert.equal(wide.scrollLeft,426)
console.log('Pane center queue: PASS')
