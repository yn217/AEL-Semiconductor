import assert from 'node:assert/strict'
import {judgmentState, comparisonPaths} from '../viewer/features/contracts/interface-contract.mjs'

const ctx = {snapshot: 'S1', profile: 'P1'}
assert.equal(judgmentState('ok', null, ctx), 'ok')
assert.equal(judgmentState('mismatch', null, ctx), 'mismatch')
assert.equal(judgmentState('unknown', null, ctx), 'unknown')
assert.equal(judgmentState(undefined, null, ctx), 'unknown')
assert.equal(judgmentState('probably-ok', null, ctx), 'unknown')   // never invent a verdict
assert.equal(judgmentState('ok', {snapshot: 'S0', profile: 'P1'}, ctx), 'stale')
assert.equal(judgmentState('ok', {snapshot: 'S1', profile: 'P2'}, ctx), 'stale')

const item = {sides: {rtl: 'available', spec: 'unknown', sva: 'unknown'}, endpoints: [{artifactId: 'A1'}]}
assert.deepEqual(comparisonPaths(item).map(p => [p.role, p.missing]), [['spec', true], ['rtl', false], ['sva', true]])
assert.equal(comparisonPaths({sides: {rtl: 'available'}, endpoints: [{artifactId: null}]}).find(p => p.role === 'rtl').missing, true)
assert.equal(comparisonPaths({}).every(p => p.missing), true)
console.log('interface_contract ok')
