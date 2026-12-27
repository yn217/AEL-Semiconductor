import assert from 'node:assert/strict'
import {ruleOutputEvidence,valueLabel} from '../viewer/features/decision-table/decision-preview.mjs'

const rule={expectations:{zero:{kind:'literal',value:{type:'integer',value:'0'},sourceAnchorRefs:['A-0']},
  hold:{kind:'hold',sourceAnchorRefs:['A-H']}},priorityAnchorRefs:['A-P']}
assert.deepEqual(ruleOutputEvidence(rule,'zero').sourceAnchorRefs,['A-0'])
assert.deepEqual(ruleOutputEvidence(rule,'hold').sourceAnchorRefs,['A-H'])
assert.deepEqual(ruleOutputEvidence(rule,'hold').priorityAnchorRefs,['A-P'])
assert.equal(ruleOutputEvidence(rule,'missing'),null)
assert.equal(valueLabel(ruleOutputEvidence(rule,'zero').expectation),'integer: 0')
assert.equal(valueLabel(ruleOutputEvidence(rule,'hold').expectation),'hold')
