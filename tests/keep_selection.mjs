import assert from 'node:assert/strict'
import {isVisible,revealOffset,findVisibleSelection,keepSelectionVisible} from '../viewer/state/keep-selection.mjs'

const pane={top:100,bottom:400}            // 300px pane
const inside={top:200,bottom:220}, below={top:600,bottom:620}, above={top:20,bottom:40}
assert.equal(isVisible(pane,inside),true)
assert.equal(isVisible(pane,below),false)
assert.equal(isVisible(pane,{top:90,bottom:110}),false)   // straddling the top edge is not visible
assert.equal(isVisible({top:100,bottom:110},{top:100,bottom:124}),true)
assert.equal(isVisible({top:100,bottom:110},{top:105,bottom:129}),false)

// Not visible before the resize (the reviewer scrolled away on purpose): leave it alone.
assert.equal(revealOffset(pane,below,500,false),null)
// Still visible after the resize: nothing to do.
assert.equal(revealOffset(pane,inside,500,true),null)
// Visible before, now below the pane: centre it. item is 500px below the pane top; the pane shows 300px.
assert.equal(revealOffset(pane,below,1000,true),1000+(600-100)-(300-20)/2)
// Now above the pane: scroll up, never below 0.
assert.equal(revealOffset(pane,above,1000,true),1000+(20-100)-(300-20)/2)
assert.equal(revealOffset(pane,{top:-500,bottom:-480},100,true),0)
// An item taller than the pane is aligned to its top, not pushed off by a negative centring term.
assert.equal(revealOffset(pane,{top:600,bottom:1000},0,true),500)
// Garbage geometry yields no scroll instead of NaN.
assert.equal(revealOffset(pane,{top:NaN,bottom:NaN},0,true),null)
globalThis.MutationObserver=class { observe(){} }
globalThis.ResizeObserver=class { observe(){} }
let height=300
const listeners=new Map()
const rows=Array.from({length:10},(_,i)=>({
  getBoundingClientRect(){return {top:i*20-viewport.scrollTop,bottom:i*20+20-viewport.scrollTop}},
  matches:()=>true
}))
const viewport={
  scrollTop:80, getBoundingClientRect:()=>({top:0,bottom:height,left:0,right:100}),
  querySelectorAll:()=>rows, contains:row=>rows.includes(row),
  addEventListener:(event,fn)=>{listeners.set(event,fn)}
}
assert.equal(findVisibleSelection(viewport),rows[4])
const keeper=keepSelectionVisible(viewport,()=>findVisibleSelection(viewport))
// The selected row was visible before the viewport shrank.
viewport.scrollTop=0
keeper.remember()
height=50
assert.equal(keeper.restore(),false)
height=300;viewport.scrollTop=0
const selected=rows[8]
const fixed=keepSelectionVisible(viewport,()=>selected)
height=60
assert.equal(fixed.restore(),true)
assert.equal(isVisible(viewport.getBoundingClientRect(),selected.getBoundingClientRect()),true)
// Deliberately scrolling away disables restoration.
viewport.scrollTop=0;listeners.get('wheel')();listeners.get('scroll')()
assert.equal(fixed.restore(),false)
// Round trip: shrinking then growing keeps the selected row visible.
{
  height=300;viewport.scrollTop=0
  const sel=rows[8]
  const roundTrip=keepSelectionVisible(viewport,()=>sel)
  for(const h of [60,300,60,300]){
    height=h
    roundTrip.restore()
    assert.equal(isVisible(viewport.getBoundingClientRect(),sel.getBoundingClientRect()),true)
    assert.ok(viewport.scrollTop>=0)
  }
}
console.log('keep selection ok')

// A scrollbar or accessibility scroll may have no preceding wheel event.
// A subsequent layout resize must not drag the reader back to the selection.
{
  let resize, top=0, h=300
  globalThis.ResizeObserver=class { constructor(callback){resize=callback} observe(){} }
  const events=new Map()
  const item={dataset:{sourceLine:'8',sourceArtifact:'spec'},matches:()=>true,
    getBoundingClientRect:()=>({top:160-top,bottom:180-top})}
  const pane={get scrollTop(){return top},set scrollTop(value){top=value},
    getBoundingClientRect:()=>({top:0,bottom:h,left:0,right:100}),
    addEventListener:(name,callback)=>events.set(name,callback),
    querySelectorAll:()=>[item],contains:()=>true,querySelector:()=>item}
  keepSelectionVisible(pane,()=>item)
  top=220
  events.get('scroll')()
  h=250
  resize()
  assert.equal(top,220)
}
