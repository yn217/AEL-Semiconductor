import assert from 'node:assert/strict'
import {gapFocusIndex} from '../viewer/features/operation-combination/interaction-preview.mjs'

assert.equal(gapFocusIndex('ArrowRight',0,5),1)
assert.equal(gapFocusIndex('ArrowDown',2,5),3)
assert.equal(gapFocusIndex('ArrowUp',0,5),0)
assert.equal(gapFocusIndex('ArrowDown',4,5),4)
assert.equal(gapFocusIndex('Home',3,5),0)
assert.equal(gapFocusIndex('End',0,5),4)
assert.equal(gapFocusIndex('Enter',0,5),null)
assert.equal(gapFocusIndex('ArrowDown',-1,5),null)
assert.equal(gapFocusIndex('Home',0,0),null)
