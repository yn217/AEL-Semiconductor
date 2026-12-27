import test from 'node:test'
import assert from 'node:assert/strict'
import {candidatesByFailure} from '../viewer/features/contracts/failure-analysis.mjs'
test('failure hypotheses only attach through explicit failure references',()=>{
  const a={failureRef:'CP-A',hypothesis:'upstream_mismatch'},b={failureRef:'CP-B',hypothesis:'checker_error'}
  const index=candidatesByFailure([a,b,{hypothesis:'CP-A'}])
  assert.deepEqual(index.get('CP-A'),[a])
  assert.deepEqual(index.get('CP-B'),[b])
  assert.equal(index.size,2)
})
