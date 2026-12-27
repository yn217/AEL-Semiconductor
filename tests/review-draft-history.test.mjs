import test from 'node:test'
import assert from 'node:assert/strict'
import {createReviewDraftHistory} from '../viewer/features/spec-rtl/review-draft-history.mjs'

test('draft history isolates targets and drops redo after a new edit', () => {
  const h = createReviewDraftHistory(2)
  const value = reason => ({action:'hold', reason, correctionOf:null})
  h.seed('a', value('')); h.seed('b', value('other'))
  h.push('a', value('one')); h.push('a', value('two'))
  assert.equal(h.move('a','undo').reason, 'one')
  assert.equal(h.move('a','redo').reason, 'two')
  h.move('a','undo'); h.push('a', value('new'))
  assert.equal(h.move('a','redo'), null)
  assert.equal(h.move('b','undo'), null)
  h.remove('a'); assert.equal(h.move('a','undo'), null)
})

test('history preserves correction version and bounds old entries', () => {
  const h = createReviewDraftHistory(1)
  h.seed('a', {action:'hold',reason:''})
  h.push('a', {action:'approve',reason:'',correctionOf:2})
  h.push('a', {action:'approve',reason:'checked',correctionOf:2})
  assert.equal(h.move('a','undo').correctionOf, 2)
  assert.equal(h.move('a','undo'), null)
  h.clear(); assert.equal(h.move('a','redo'), null)
})
