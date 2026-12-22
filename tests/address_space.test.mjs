import assert from 'node:assert/strict'
import { regionRows, overlapRows, accessRow, selectRow } from '../viewer/features/contracts/address-space.mjs'

const cur = { snapshot: 's1', profile: 'p1' }
const ev = { decodeAnchor: 'rtl:a', errorSpecAnchor: null }
const analysis = { snapshot: 's1', profile: 'p1',
  regions: [{ id: 'a', status: 'ok', reason: null, ...ev }],
  overlaps: [{ regions: ['a', 'b'], kind: 'overlap', decodeWinner: 'unknown', evidence: [ev, {}] }] }

const rows = regionRows(analysis, cur)
assert.equal(rows[0].decodeRtl.anchor, 'rtl:a')
assert.equal(rows[0].errorSpec.missing, true)
assert.equal(rows[0].stale, false)
assert.equal(selectRow(rows[0], 'errorSpec', {}).missing, 'errorSpec')
assert.equal(selectRow(rows[0], 'decodeRtl', {}).anchor, 'rtl:a')

const ov = overlapRows(analysis, cur)
assert.equal(ov[0].decodeWinner, 'unknown')
assert.equal(ov[0].targets[1].decodeRtl.missing, true)

assert.equal(regionRows(analysis, { snapshot: 's2', profile: 'p1' })[0].stale, true)
const acc = accessRow({ snapshot: 's1', profile: 'p1', result: 'hit', reason: null, regions: ['a'], evidence: [ev] },
  { snapshot: 's1', profile: 'p2' })
assert.equal(acc.result, 'stale')
console.log('address_space.test.mjs ok')
