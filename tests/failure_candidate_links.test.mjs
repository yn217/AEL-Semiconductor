import test from 'node:test'
import assert from 'node:assert/strict'
import {candidatesByFailure,valueText} from '../viewer/features/contracts/failure-analysis.mjs'
test('typed expected/actual show the value when known and unknown otherwise',()=>{
  assert.equal(valueText({state:'known',value:5}),'5')
  assert.equal(valueText({state:'known',value:0}),'0')
  assert.equal(valueText({state:'unavailable'}),'unknown')
  assert.equal(valueText(undefined),'unknown')
})
test('failure hypotheses only attach through explicit failure references',()=>{
  const a={failureRef:'CP-A',hypothesis:'upstream_mismatch'},b={failureRef:'CP-B',hypothesis:'checker_error'}
  const index=candidatesByFailure([a,b,{hypothesis:'CP-A'}])
  assert.deepEqual(index.get('CP-A'),[a])
  assert.deepEqual(index.get('CP-B'),[b])
  assert.equal(index.size,2)
})
