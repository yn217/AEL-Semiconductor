import assert from 'node:assert/strict'
import {createTextHistory} from '../viewer/state/text-history.mjs'
let time=0
const h=createTextHistory({maxEntries:3,maxBytes:100,now:()=>time})
h.reset('a');h.push('ab');time=100;h.push('abc')
assert.equal(h.undo(),'a')
assert.equal(h.redo(),'abc')
h.push('abcd',{group:false});assert.equal(h.undo(),'abc')
h.push('other',{group:false});assert.equal(h.canRedo,false)
h.push('last',{group:false});assert.equal(h.undo(),'other');assert.equal(h.undo(),'abc')
assert.equal(h.canUndo,false)
