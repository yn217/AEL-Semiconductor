import assert from 'node:assert/strict'
import {keepSelectionVisible} from '../viewer/state/keep-selection.mjs'

let observer, frame, queries=0, selected
globalThis.MutationObserver=class {
  constructor(callback){this.callback=callback;this.records=[];observer=this}
  observe(){}
  takeRecords(){return this.records.splice(0)}
}
globalThis.ResizeObserver=class { observe(){} }
globalThis.requestAnimationFrame=callback=>{frame=callback;return 1}
const listeners=new Map()
const bounds={top:0,bottom:100,left:0,right:100}
const row=(line,top)=>({dataset:{sourceLine:String(line),sourceArtifact:'rtl'},
  getBoundingClientRect:()=>({top,bottom:top+20}),matches:()=>true})
selected=[row(1,10)]
const pane={scrollTop:0,getBoundingClientRect:()=>bounds,
  querySelectorAll:()=>{queries++;return [...selected]},
  contains:item=>selected.includes(item),querySelector:()=>null,
  addEventListener:(event,callback)=>listeners.set(event,callback)}
const keeper=keepSelectionVisible(pane,null)
assert.equal(queries,1)
for(let i=0;i<10;i++)listeners.get('scroll')()
assert.equal(queries,1,'unchanged selection should reuse its row list')

// A synchronous selection change can precede observer delivery.
selected=[row(2,150)]
observer.records.push({})
listeners.get('scroll')()
assert.equal(queries,2)
assert.equal(keeper.restore(),true)
assert.ok(pane.scrollTop>0)
assert.equal(queries,2)
assert.equal(typeof frame,'function')
frame()
assert.equal(queries,2)

selected=[row(3,10)]
observer.callback([{}])
frame()
assert.equal(queries,3,'delivered mutations invalidate the cached list')
console.log('selection cache ok')
