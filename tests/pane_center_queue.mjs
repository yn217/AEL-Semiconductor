import assert from 'node:assert/strict'
import {createPaneCenterQueue} from '../viewer/source-window.mjs'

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
