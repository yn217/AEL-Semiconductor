import test from 'node:test'
import assert from 'node:assert/strict'
import {refreshedReviewIndex} from '../viewer/services/human-review.mjs'

test('queue refresh follows the same versioned target after reordering',()=>{
  const rows=[{target:'B',version:'1'},{target:'A',version:'2'}]
  assert.equal(refreshedReviewIndex(rows,{target:'A',version:'2'}),1)
  assert.equal(refreshedReviewIndex(rows,{target:'A',version:'1'}),-1)
  assert.equal(refreshedReviewIndex(rows,{target:'C',version:'1'}),-1)
  assert.equal(refreshedReviewIndex(rows,null),-1)
})
