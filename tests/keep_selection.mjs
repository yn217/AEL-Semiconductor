import assert from 'node:assert/strict'
import {isVisible,revealOffset} from '../viewer/keep-selection.mjs'

const pane={top:100,bottom:400}            // 300px pane
const inside={top:200,bottom:220}, below={top:600,bottom:620}, above={top:20,bottom:40}
assert.equal(isVisible(pane,inside),true)
assert.equal(isVisible(pane,below),false)
assert.equal(isVisible(pane,{top:90,bottom:110}),false)   // straddling the top edge is not visible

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
console.log('keep selection ok')
