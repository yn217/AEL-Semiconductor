import test from 'node:test'
import assert from 'node:assert/strict'
import {timingDraft,parseTimingDraft} from '../viewer/features/gap-review/timing-draft.mjs'

test('timing draft preserves explicit origin, domain, delay and phase',()=>{
  const value={origin:'read request',clock:'clk',delay:'2',unit:'cycle',phase:'post'}
  assert.deepEqual(parseTimingDraft(timingDraft(value)),value)
  assert.throws(()=>timingDraft({...value,delay:'1.5'}))
  assert.throws(()=>timingDraft({...value,clock:''}))
  assert.equal(parseTimingDraft('same cycle'),null)
})
