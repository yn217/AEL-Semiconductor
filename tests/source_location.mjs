import assert from 'node:assert/strict'
import {sourceLocation,setupSourceLocations} from '../viewer/features/spec-rtl/source-location.mjs'

const rect=(top,bottom)=>({top,bottom})
let row={classList:{contains:()=>false},getClientRects:()=>[1],getBoundingClientRect:()=>rect(30,50)}
const pane={getClientRects:()=>[1],querySelector:()=>row,getBoundingClientRect:()=>rect(10,100),
  firstElementChild:{classList:{contains:()=>false}}}
const view={art:'RTL',first:20,rows:Array(30)}
const anchor=line=>({artifact:'RTL',snapshot:{span:{startLine:line}}})
assert.equal(sourceLocation(pane,view,anchor(25)),'visible')
row.getBoundingClientRect=()=>rect(-20,5)
assert.equal(sourceLocation(pane,view,anchor(25)),'above')
row.getBoundingClientRect=()=>rect(110,130)
assert.equal(sourceLocation(pane,view,anchor(25)),'below')
row.classList.contains=()=>true
assert.equal(sourceLocation(pane,view,anchor(25)),'folded')
row=null
assert.equal(sourceLocation(pane,view,anchor(10)),'above')
assert.equal(sourceLocation(pane,view,anchor(50)),'below')
assert.equal(sourceLocation(pane,view,anchor(25)),null,'a rendered document may omit source lines')
assert.equal(sourceLocation(pane,view,{...anchor(25),artifact:'OTHER'}),null)
// Folding and switching compact panes must refresh the jump even without a scroll.
{
  const events=()=>({listeners:new Map(),addEventListener(name,fn){this.listeners.set(name,fn)},
    removeEventListener(name){this.listeners.delete(name)}})
  const win=events(), paneEvents=events(), frames=[], buttons=[]
  const button={remove(){}}
  const sourcePane={...paneEvents,...pane,parentElement:{querySelector:()=>null},before(b){buttons.push(b)}}
  globalThis.window=win
  globalThis.document={createElement:()=>button,addEventListener(){},removeEventListener(){}}
  globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length}
  globalThis.cancelAnimationFrame=()=>{}
  const locations=setupSourceLocations({rtl:sourcePane},()=>view,()=>{})
  const selected=anchor(10)
  locations.set('rtl',selected);frames.shift()()
  while(frames.length)frames.shift()()
  assert.equal(button.hidden,false)
  locations.set('rtl',selected)
  assert.equal(frames.length,0,'unchanged selection must not force another layout read')
  locations.schedule('rtl');assert.equal(frames.length,1);frames.shift()()
  sourcePane.listeners.get('sv-fold-changed')();assert.equal(frames.length,1);frames.shift()()
  win.listeners.get('sael:split-measure')();assert.equal(frames.length,1);frames.shift()()
  locations.dispose()
  assert.equal(sourcePane.listeners.size,0);assert.equal(win.listeners.size,0)
}
console.log('Source location: PASS')
