import {requiresReviewReopen} from '../viewer/services/human-review.mjs'
import test from 'node:test'
import assert from 'node:assert/strict'
import {refreshedReviewIndex,reviewFollowupText} from '../viewer/services/human-review.mjs'
import {reviewDraftReapplyIndex} from '../viewer/services/human-review.mjs'

test('draft reapplication requires the exact refreshed target and policy',()=>{
  const conflict={target:'A',version:2,policy:'p',scope:'s',metric:'m'}
  const page={fresh:true,policy:'p',items:[{target:'A',version:2}]}
  assert.equal(reviewDraftReapplyIndex(conflict,page,'s','m'),0)
  assert.equal(reviewDraftReapplyIndex(conflict,{...page,fresh:false},'s','m'),-1)
  assert.equal(reviewDraftReapplyIndex(conflict,{...page,items:[{target:'A',version:3}]},'s','m'),-1)
  assert.equal(reviewDraftReapplyIndex(conflict,page,'other','m'),-1)
})
import {reviewConflict} from '../viewer/services/human-review.mjs'

test('conflict detection checks target, version, freshness and policy',()=>{
  const row={target:'A',version:2},page={fresh:true,policy:'p',items:[row]}
  assert.equal(reviewConflict(row,page,'p'),false)
  for(const changed of [{...page,fresh:false},{...page,policy:'q'},
    {...page,items:[{target:'A',version:3}]},{...page,items:[{target:'B',version:2}]}])
    assert.equal(reviewConflict(row,changed,'p'),true)
})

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
