import assert from 'node:assert/strict'
import {aiDockPlacement,aiDockAvailableWidth} from '../viewer/features/ai-review/ai-dock-placement.mjs'

assert.equal(aiDockPlacement('right', 1016, 776), 'right')
assert.equal(aiDockPlacement('right', 1015, 776), 'bottom')
assert.equal(aiDockPlacement('right', 1200, 1040), 'bottom')
assert.equal(aiDockPlacement('right', 1280, 1040), 'right')
assert.equal(aiDockPlacement('bottom', 2000, 776), 'bottom')
// A temporary narrow viewport leaves the preferred placement intact.
const preferred = 'right'
assert.equal(aiDockPlacement(preferred, 900, 776), 'bottom')
assert.equal(aiDockPlacement(preferred, 1400, 776), 'right')
// The DOM still has the old layout when the maximize handler runs.
assert.equal(aiDockAvailableWidth(820, 280, true), 1100)
assert.equal(aiDockPlacement('right', aiDockAvailableWidth(820, 280, true), 776), 'right')
assert.equal(aiDockAvailableWidth(1100, 1100, false), 1100)
assert.equal(aiDockPlacement('right', aiDockAvailableWidth(900, 900, false), 776), 'bottom')
console.log('AI dock placement: PASS')
