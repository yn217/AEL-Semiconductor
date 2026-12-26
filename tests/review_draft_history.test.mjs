import test from 'node:test'
import assert from 'node:assert/strict'
import {createReviewDraftHistory} from '../viewer/services/review-draft-history.mjs'

test('undo and redo affect only the selected local draft',()=>{
  const h=createReviewDraftHistory(3)
  const value=reason=>({decision:'APPROVE',reason})
  h.seed('A',value(''));h.record('A',value('確認'));h.seed('B',value('別'))
  assert.deepEqual(h.move('A',-1),value(''))
  assert.deepEqual(h.available('B'),{undo:false,redo:false})
  assert.deepEqual(h.move('A',1),value('確認'))
  h.move('A',-1);h.record('A',value('変更'))
  assert.equal(h.move('A',1),null)
  h.clear('A');assert.equal(h.move('A',-1),null)
})
