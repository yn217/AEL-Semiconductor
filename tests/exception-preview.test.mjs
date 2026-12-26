import test from 'node:test'
import assert from 'node:assert/strict'
import {conditionOverlap,exceptionDraft,parseExceptionDraft} from '../viewer/features/gap-review/exception-preview.mjs'

test('bounded Boolean overlap provides a witness and preserves unknown syntax',()=>{
  assert.equal(conditionOverlap('empty && rd_en','!empty').status,'disjoint')
  const overlap=conditionOverlap('empty && rd_en',"rd_en == 1'b1")
  assert.deepEqual(overlap,{status:'overlap',witness:{empty:1,rd_en:1}})
  assert.equal(conditionOverlap('count > 3','empty').status,'unknown')
  assert.equal(conditionOverlap(Array.from({length:9},(_,i)=>'s'+i).join(' || '),'a').status,'unknown')
  assert.deepEqual(parseExceptionDraft(exceptionDraft('empty','hold','01')),{condition:'empty',effect:'hold',priority:'1'})
})
