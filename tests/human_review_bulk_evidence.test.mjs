import test from 'node:test'
import assert from 'node:assert/strict'
import {bulkEvidenceDisplayed,confirmedBulkTargets,excerptRangeCovered} from '../viewer/services/human-review.mjs'

test('source evidence requires complete contiguous page coverage',()=>{
  assert.equal(excerptRangeCovered([[1,8],[17,20]],1,20),false)
  assert.equal(excerptRangeCovered(new Map([[9,16],[1,8],[17,20]]),1,20),true)
  assert.equal(excerptRangeCovered([],1,1),false)
})

test('each target needs all of its own evidence before confirmation',()=>{
  const displayed=new Set(['A'])
  assert.equal(bulkEvidenceDisplayed(['A','B'],displayed),false)
  assert.equal(bulkEvidenceDisplayed([],displayed),false)
  assert.equal(bulkEvidenceDisplayed(['A',null],displayed),false)
  displayed.add('B')
  assert.equal(bulkEvidenceDisplayed(['A','B'],displayed),true)
  assert.equal(bulkEvidenceDisplayed(['C'],displayed),false)
  assert.equal(confirmedBulkTargets(['T1','T2'],new Set(['T1']),true),null)
})
