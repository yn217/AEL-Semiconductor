import assert from 'node:assert/strict'
import {aiDockPlacement,aiDockLayoutState,aiDockAvailableWidth,clampAiDockSize} from '../viewer/features/ai-review/ai-dock-placement.mjs'

assert.equal(aiDockPlacement('right', 1016, 776), 'right')
assert.equal(aiDockPlacement('right', 1015, 776), 'bottom')
assert.equal(aiDockPlacement('right', 1200, 1040), 'bottom')
assert.equal(aiDockPlacement('right', 1280, 1040), 'right')
assert.equal(aiDockPlacement('bottom', 2000, 776), 'bottom')
// A temporary narrow viewport leaves the preferred placement intact.
const preferred = 'right'
assert.deepEqual(aiDockLayoutState(preferred, 900, 776), {placement:'right',suggestBottom:true})
assert.deepEqual(aiDockLayoutState(preferred, 1400, 776), {placement:'right',suggestBottom:false})
assert.deepEqual(aiDockLayoutState('bottom', 1400, 776), {placement:'bottom',suggestBottom:false})
assert.equal(aiDockPlacement(preferred, 900, 776), 'bottom')
assert.equal(aiDockPlacement(preferred, 1400, 776), 'right')
// The DOM still has the old layout when the maximize handler runs.
assert.equal(aiDockAvailableWidth(820, 280, true), 1100)
assert.equal(aiDockPlacement('right', aiDockAvailableWidth(820, 280, true), 776), 'right')
assert.equal(aiDockAvailableWidth(1100, 1100, false), 1100)
assert.equal(aiDockPlacement('right', aiDockAvailableWidth(900, 900, false), 776), 'bottom')
// Splitter drag and keyboard steps are clamped to the 120-480px bottom range and 240-320px right range.
assert.equal(clampAiDockSize(240, 120, 480), 240)
assert.equal(clampAiDockSize(100, 120, 480), 120)
assert.equal(clampAiDockSize(600, 120, 480), 480)
assert.equal(clampAiDockSize(300.6, 120, 480), 301)
assert.equal(clampAiDockSize('300', 240, 320), 300)
assert.equal(clampAiDockSize(400, 240, 320), 320)
assert.equal(clampAiDockSize(NaN, 120, 480), 120)
assert.equal(clampAiDockSize(undefined, 240, 320), 240)
console.log('AI dock placement: PASS')
