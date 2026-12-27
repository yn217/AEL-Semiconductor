import assert from 'node:assert/strict'
import { regionRows, overlapRows, accessRow, selectRow, renderAddressSpace, acceptAddressSpaceResponse } from '../viewer/features/contracts/address-space.mjs'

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
class El {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.textContent = '' }
  append(...c) { this.children.push(...c) }
  replaceChildren() { this.children = [] }
  all(pred, out = []) { for (const c of this.children) { if (pred(c)) out.push(c); c.all(pred, out) } return out }
}
const doc = { createElement: t => new El(t) }
const view = { snapshotId: 's1', profileId: 'p1', status: 'ok', reason: null, findings: [{ code: 'stale-snapshot', id: 'R9', detail: 'x' }],
  spaces: [{ id: 'SP', status: 'ok', reason: null,
    regions: [{ id: 'a', status: 'ok', reason: null, base: 0, end: 16, decodeAnchor: null, errorSpecAnchor: null, sourceAnchorRefs: ['ANC-1'] },
      { id: 'b', status: 'unknown', reason: 'base/size missing', decodeAnchor: null, errorSpecAnchor: null, sourceAnchorRefs: [] }],
    overlaps: [{ regions: ['a', 'c'], kind: 'overlap', decodeWinner: 'unknown', aliasVerdict: null, aliasReasons: [], start: 0x10, end: 0x20, evidence: [ev, ev], sourceAnchorRefs: ['ANC-1'] }],
    accesses: [{ id: 'ACC', result: 'unknown', reason: 'burst', regions: [], snapshot: 's1', profile: 'p1', sourceAnchorRefs: [] }] }] }
const host = new El('div')
const jumps = []
renderAddressSpace(doc, host, view, { current: 's1', jump: (a, k) => jumps.push([a, k]) })
const rowOf = (kind, id) => host.all(e => e.dataset.row === kind && (id === undefined || e.dataset.id === id))[0]
// unknown is shown as 未判定, never as a value or winner
assert.match(rowOf('region', 'b').textContent, /未判定/)
assert.doesNotMatch(rowOf('region', 'b').textContent, /\d+\.\.\d+/)
assert.match(rowOf('overlap').textContent, /優先=未判定 alias=未判定/)
assert.match(rowOf('overlap').textContent, /範囲 16\.\.32/)
assert.doesNotMatch(rowOf('overlap').textContent, /理由/)
// injected faults: a missing alias anchor and an invalid region are shown with their reason and range
const faultHost = new El('div')
const faultView = { snapshotId: 's1', profileId: 'p1', status: 'ok', reason: null, findings: [],
  spaces: [{ id: 'SP', status: 'ok', reason: null,
    regions: [{ id: 'x', status: 'invalid', reason: 'base<0 or size<=0', base: -1, end: 0, decodeAnchor: null, errorSpecAnchor: null, sourceAnchorRefs: [] }],
    overlaps: [{ regions: ['a', 'b'], kind: 'alias', decodeWinner: 'unknown', aliasVerdict: 'unknown', aliasReasons: ['alias evidence (anchor) missing'], start: 4, end: 8, evidence: [ev, ev], sourceAnchorRefs: [] }],
    accesses: [] }] }
renderAddressSpace(doc, faultHost, faultView, { current: 's1' })
assert.match(faultHost.all(e => e.dataset.row === 'region')[0].textContent, /範囲不正/)
assert.doesNotMatch(faultHost.all(e => e.dataset.row === 'region')[0].textContent, /未判定/)
assert.match(faultHost.all(e => e.dataset.row === 'overlap')[0].textContent, /範囲 4\.\.8 .*理由: alias evidence \(anchor\) missing/)
assert.match(rowOf('access', 'ACC').textContent, /アクセス ACC: 未判定/)
assert.doesNotMatch(rowOf('access', 'ACC').textContent, /hit|ok/)
// jump buttons: missing decode/error-spec anchors are disabled and say so; source anchor jumps
const btns = rowOf('region', 'a').all(e => e.tag === 'button')
const byKind = k => btns.find(b => b.dataset.jump === k)
assert.equal(byKind('decodeRtl').disabled, true)
assert.match(byKind('decodeRtl').textContent, /根拠なし/)
byKind('decodeRtl').onclick()
assert.deepEqual(jumps, [])
byKind('source').onclick()
assert.deepEqual(jumps, [['ANC-1', 'source']])
assert.equal(host.all(e => e.dataset.finding === 'stale-snapshot').length, 1)
// another snapshot than current: every jump disabled
renderAddressSpace(doc, host, view, { current: 's2' })
assert.ok(host.all(e => e.tag === 'button').every(b => b.disabled))
// abnormal: empty / invalid payload and version mismatch
renderAddressSpace(doc, host, {}, { current: 's1' })
assert.equal(host.children.length, 0)
assert.equal(acceptAddressSpaceResponse(null, 's1').ok, false)
assert.equal(acceptAddressSpaceResponse({ snapshotId: 's2', spaces: [] }, 's1').reason, 'snapshot-mismatch')
assert.equal(acceptAddressSpaceResponse({ snapshotId: 's1', spaces: [] }, 's1').ok, true)
console.log('address_space.test.mjs ok')
