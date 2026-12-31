import test from 'node:test'
import assert from 'node:assert/strict'
import {aspectRequirementEvidence} from '../viewer/features/spec-rtl/semantic-review.mjs'
const req={applicability:{condition:'WIDTH=32'},selectedFieldId:'AC-1',acceptance:[
  {id:'AC-1',condition:'empty',expected:'hold',timing:'post[n]',exceptions:['reset']},
  {id:'AC-2',condition:'full',expected:'write'}]}
test('aspect evidence respects the selected acceptance and preserves explicit values',()=>{
  assert.deepEqual(aspectRequirementEvidence(req,'guard'),[{label:'AC-1',value:'empty'}])
  assert.deepEqual(aspectRequirementEvidence(req,'exception'),[{label:'AC-1',value:['reset']}])
  assert.deepEqual(aspectRequirementEvidence(req,'scope'),[{label:'適用条件',value:{condition:'WIDTH=32'}}])
})
test('missing structured evidence remains unknown',()=>{
  assert.deepEqual(aspectRequirementEvidence(req,'width'),[])
  assert.deepEqual(aspectRequirementEvidence(req,'clock_reset'),[])
  assert.deepEqual(aspectRequirementEvidence(null,'guard'),[])
})

import {compareExplicitAspect} from '../viewer/features/spec-rtl/explicit-comparison.mjs'
test('structured explicit values preserve priority order and unknown fields',()=>{
  const state=(a,b)=>compareExplicitAspect('priority',{expression:a},{expression:b})[0].state
  assert.equal(state(['reset','read'],['read','reset']),'MISMATCH_CANDIDATE')
  assert.equal(state({a:0,b:false},{b:false,a:0}),'MATCH_CANDIDATE')
  assert.equal(state(['reset',null],['reset',null]),'UNKNOWN')
  assert.equal(state([],[]),'MATCH_CANDIDATE')
  assert.equal(state(1,'1'),'MISMATCH_CANDIDATE')
})
