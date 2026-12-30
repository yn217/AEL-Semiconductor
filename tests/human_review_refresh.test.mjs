import {requiresReviewReopen} from '../viewer/services/human-review.mjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import {refreshedReviewIndex,reviewFollowupText} from '../viewer/services/human-review.mjs'

test('queue refresh follows the same versioned target after reordering',()=>{
  const rows=[{target:'B',version:'1'},{target:'A',version:'2'}]
  assert.equal(refreshedReviewIndex(rows,{target:'A',version:'2'}),1)
  assert.equal(refreshedReviewIndex(rows,{target:'A',version:'1'}),-1)
  assert.equal(refreshedReviewIndex(rows,{target:'C',version:'1'}),-1)
  assert.equal(refreshedReviewIndex(rows,null),-1)
})

test('deferred follow-up identifies owner and deadline without changing the decision',()=>{
  assert.equal(reviewFollowupText(null),'')
  assert.equal(reviewFollowupText({due:'2020-01-01',owner:'bob',overdue:true}),
    '期限超過 · 2020-01-01 · 担当 bob')
})

test('persisted decisions require a separate reopen',()=>{
  assert.equal(requiresReviewReopen('APPROVED'),true)
  assert.equal(requiresReviewReopen('REJECTED'),false)
  assert.equal(requiresReviewReopen('REOPENED'),false)
  assert.equal(requiresReviewReopen('PENDING'),false)
})
