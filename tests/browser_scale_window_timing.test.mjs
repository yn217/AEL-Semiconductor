import test from 'node:test'
import assert from 'node:assert/strict'
import {windowTiming} from './browser_scale_window_timing.mjs'

const entry = (id, startTime, responseEnd, description = '') => ({
  name: `/api/browse/s/window/${id}?compact=1`, startTime, responseEnd,
  serverTiming: [{name: 'window-core', duration: 2, description}]
})

test('distinguishes prefetch, current request, reuse and missing timing', () => {
  const entries = [entry('R', 1, 5), entry('other', 12, 18)]
  assert.deepEqual(windowTiming(entries, 'R', 10, 20, false), {origin: 'prefetch', coreMs: 2})
  assert.equal(windowTiming(entries, 'R', 10, 20, true).origin, 'previous-selection')
  entries.push(entry('R', 11, 19, 'wire-cache-hit'))
  assert.deepEqual(windowTiming(entries, 'R', 10, 20, true), {origin: 'selection-request', coreMs: null})
  assert.equal(windowTiming(entries, 'absent', 10, 20, false).origin, 'missing')
})
