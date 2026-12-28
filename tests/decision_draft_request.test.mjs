import assert from 'node:assert/strict'
import {createDecisionRequestGate} from '../viewer/features/decision-table/decision-preview.mjs'

const gate=createDecisionRequestGate()
const old=gate.begin(),latest=gate.begin()
assert.equal(old.aborted,true)
assert.equal(gate.isCurrent(old),false)
assert.equal(gate.isCurrent(latest),true)
gate.cancel()
assert.equal(latest.aborted,true)
assert.equal(gate.isCurrent(latest),false)
const reopened=gate.begin()
assert.equal(gate.isCurrent(reopened),true)
assert.equal(gate.isCurrent(latest),false)
console.log('Decision draft request gate: PASS')
