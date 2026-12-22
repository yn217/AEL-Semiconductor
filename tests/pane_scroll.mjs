import assert from 'node:assert/strict'
import {centerScrollDelta,focusHorizontalDelta} from '../viewer/features/spec-rtl/source-window.mjs'
const pane={top:100,bottom:500}
assert.equal(centerScrollDelta({top:150,bottom:180},pane,40),0)
assert.equal(centerScrollDelta({top:110,bottom:130},pane,40),-200)
assert.equal(centerScrollDelta({top:600,bottom:620},pane,40),290)
assert.equal(centerScrollDelta({top:480,bottom:510},pane,40),175)
const horizontal={left:100,right:400}
assert.equal(focusHorizontalDelta({left:150,right:250},horizontal),0)
assert.equal(focusHorizontalDelta({left:450,right:500},horizontal),326)
assert.equal(focusHorizontalDelta({left:60,right:90},horizontal),-64)
assert.equal(focusHorizontalDelta({left:150,right:900},horizontal),0)
assert.equal(focusHorizontalDelta({left:450,right:1200},horizontal),326)
console.log('Pane scroll geometry: PASS')
