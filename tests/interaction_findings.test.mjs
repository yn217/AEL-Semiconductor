import assert from 'node:assert/strict'
import {expectationFindings} from '../viewer/features/operation-combination/interaction-preview.mjs'

const findings=[
  {code:'missing_value',expectationIds:['E0']},
  {code:'conflicting_literals',expectationIds:['E1','E2']},
  {code:'discontinuous_literals',expectationIds:['E2','E3']}
]
assert.deepEqual(expectationFindings(findings,'E0'),['期待値未記載'])
assert.deepEqual(expectationFindings(findings,'E1'),['同一時点の整数期待値が競合'])
assert.equal(expectationFindings(findings,'E2').length,2)
assert.deepEqual(expectationFindings(findings,'E4'),[])
