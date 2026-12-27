import assert from 'node:assert/strict'
import {judgmentState, comparisonPaths, unresolvedRows} from '../viewer/features/contracts/interface-contract.mjs'

const ctx = {snapshot: 'S1', profile: 'P1'}
assert.equal(judgmentState('ok', null, ctx), 'unknown')
assert.equal(judgmentState('mismatch', ctx, ctx), 'mismatch')
assert.equal(judgmentState('unknown', null, ctx), 'unknown')
assert.equal(judgmentState(undefined, null, ctx), 'unknown')
assert.equal(judgmentState('probably-ok', null, ctx), 'unknown')   // never invent a verdict
assert.equal(judgmentState('ok', {snapshot: 'S0', profile: 'P1'}, ctx), 'stale')
assert.equal(judgmentState('ok', {snapshot: 'S1', profile: 'P2'}, ctx), 'stale')

const item = {sides: {rtl: 'available', spec: 'unknown', sva: 'unknown'}, endpoints: [{artifactId: 'A1'}]}
assert.deepEqual(comparisonPaths(item).map(p => [p.role, p.missing]), [['spec', true], ['rtl', false], ['sva', true]])
assert.equal(comparisonPaths({sides: {rtl: 'available'}, endpoints: [{artifactId: null}]}).find(p => p.role === 'rtl').missing, true)
assert.equal(comparisonPaths({}).every(p => p.missing), true)
assert.equal(comparisonPaths({...item, context:{snapshot:'old',profile:'P1'}},ctx).every(p=>p.missing),true)
assert.equal(comparisonPaths({context:ctx,sides:{spec:'available'},sources:{spec:[{anchorRef:'ANC-1'}]}},ctx)[0].missing,false)
assert.equal(comparisonPaths({context:ctx,sides:{spec:'available'}},ctx)[0].missing,true)
assert.deepEqual(unresolvedRows({}), [])
assert.deepEqual(unresolvedRows({
  unconnected: [{instance: 'u1', port: 'en'}],
  tieOffs: [{instance: 'u2', port: 'rst', value: "1'b0"}],
  skipped: [{instance: 'u3', port: 'd', reason: 'expression_unparsed'}, {net: 'bus', slice: [0, 3], reason: 'overlapping_slice'}],
}).map(r => [r.kind, r.label]), [['unconnected', '未接続'], ['tie_off', '定数接続'], ['unknown', '未判定'], ['unknown', '未判定']])
console.log('interface_contract ok')
