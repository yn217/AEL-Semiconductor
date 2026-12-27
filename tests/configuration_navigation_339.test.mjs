// #339 AT-04: explicit anchors resolve to the same finding from either direction.
import assert from 'node:assert/strict'
import { findingRows, configurationAnchorMatches, configurationRows } from '../viewer/features/contracts/configuration-contract.mjs'

const rows = findingRows({ findings: [
  { kind: 'parameter', name: 'P-DEPTH', legalStatus: 'illegal', anchorRefs: ['A-SPEC', 'A-RTL', 'A-SVA'] },
  { kind: 'constraint', ref: 'C-1', legalStatus: 'unknown', anchorRefs: ['A-SPEC'] },
  { kind: 'parameter', name: 'P-UNKNOWN', legalStatus: 'unknown' }
] })
for (const id of ['A-RTL', 'A-SVA']) assert.deepEqual(configurationAnchorMatches(rows, id), ['P-DEPTH'])
assert.deepEqual(configurationAnchorMatches(rows, 'A-SPEC'), ['P-DEPTH', 'C-1'])
assert.deepEqual(configurationAnchorMatches(rows, 'A-MISSING'), [])
assert.deepEqual(configurationAnchorMatches(rows, null), [])
assert.deepEqual(rows[2].anchors, [])
assert.equal(rows[2].cells[1], '未判定')
const evidence = configurationRows({ status: 'compared', evidence: [
  { id: 'E-OLD', counts: false, freshness: 'stale' }
] }).find(row => row.id === 'E-OLD')
assert.equal(evidence.cells[3], '現行ではない')
