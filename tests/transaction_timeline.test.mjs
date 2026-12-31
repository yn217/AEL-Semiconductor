import assert from 'node:assert/strict'
import test from 'node:test'
import * as T from '../viewer/features/waveform/transaction-timeline.mjs'

const ev = (id, kind, t, o = {}) => ({id, transactionRef: 'T1', instanceRef: 'u0', channelRef: 'wr', domainRef: 'clk', eventKind: kind, absoluteTime: t, localEdge: t, origin: 'observed', ...o})
const tx = (m, origin) => m.lanes.find(l => l.kind === 'transaction' && l.origin === origin)

test('same clock label in different instances cannot share local cycles',()=>{
  assert.deepEqual(T.chooseAxis([ev('a','accept',1),ev('b','accept',2,{instanceRef:'u1'})],'cycle'),
    {mode:'time',reason:'multi-instance-cycle-refused'})
})

test('adjacent events use known timestamps and stable ties',()=>{
  const events=[ev('b','accept',4),ev('a','request',4),ev('c','complete',8),ev('unknown','reset',null)]
  assert.equal(T.adjacentEvent(events,'a',1),'b')
  assert.equal(T.adjacentEvent(events,'b',-1),'a')
  assert.equal(T.adjacentEvent(events,'c',1),null)
  assert.equal(T.adjacentEvent(events,'missing',1),'a')
})

test('instance -> channel -> transaction lanes, origins separated', () => {
  const m = T.buildTimeline([ev('a', 'accept', 10), ev('b', 'accept', 11, {origin: 'expected'}), ev('c', 'accept', 12, {origin: 'solver_candidate'})])
  assert.deepEqual(m.lanes.map(l => l.kind), ['instance', 'channel', 'transaction', 'transaction', 'transaction'])
  assert.deepEqual(m.lanes.slice(2).map(l => l.originLabel).sort(), ['solver由来', '実測', '期待'].sort())
})

test('accept is a marker, in-flight a span, stall a distinct pattern', () => {
  const m = T.buildTimeline([ev('a', 'accept', 10), ev('s', 'stall', 12, {endAt: 14}), ev('d', 'complete', 20)])
  const items = tx(m, 'observed').items
  assert.ok(items.some(i => i.type === 'marker' && i.kind === 'accept'))
  assert.ok(items.some(i => i.pattern === 'stall' && i.start === 12 && i.end === 14))
  assert.ok(items.some(i => i.pattern === 'active' && i.start === 10 && i.end === 20 && !i.openEnd))
})

test('dump gap splits spans', () => {
  const m = T.buildTimeline([ev('a', 'accept', 10), ev('d', 'complete', 30)], {gaps: [{start: 15, end: 25}]})
  const act = tx(m, 'observed').items.filter(i => i.pattern === 'active')
  assert.deepEqual(act.map(i => [i.start, i.end]), [[10, 15], [25, 30]])
})

test('reset, no-response, unobserved and open_end are separate', () => {
  const cov = [{start: 0, end: 100}]
  let m = T.buildTimeline([ev('a', 'accept', 10), ev('r', 'reset', 12)], {coverage: cov})
  assert.equal(tx(m, 'observed').status, 'reset_interrupted')
  m = T.buildTimeline([ev('a', 'accept', 10)], {coverage: cov})
  assert.equal(tx(m, 'observed').status, 'no_response')
  m = T.buildTimeline([ev('a', 'accept', 10)], {coverage: [{start: 0, end: 10}]})
  assert.equal(tx(m, 'observed').status, 'open_end')
  m = T.buildTimeline([ev('a', 'accept', 10)])
  assert.equal(tx(m, 'observed').status, 'open_end')
  m = T.buildTimeline([ev('a', 'accept', 10, {origin: 'expected'})])
  assert.deepEqual(m.unobserved, ['T1'])
  m = T.buildTimeline([ev('a', 'accept', 10, {origin: 'expected'}), ev('b', 'accept', 10)])
  assert.deepEqual(m.unobserved, [])
})

test('cycle axis refused across domains; unplaced events reported', () => {
  const m = T.buildTimeline([ev('a', 'accept', 10), ev('b', 'accept', 11, {domainRef: 'clk2'})], {axis: 'cycle'})
  assert.equal(m.axis, 'time')
  assert.equal(m.axisNote, 'multi-domain-cycle-refused')
  assert.deepEqual(T.buildTimeline([ev('x', 'accept', undefined)]).unplaced, ['x'])
  assert.equal(T.buildTimeline([ev('a', 'accept', 1)], {axis: 'cycle'}).axis, 'cycle')
})

test('verdict is only what Core supplied; default unknown, reorder not FAIL', () => {
  const evs = [ev('a', 'accept', 1), ev('b', 'accept', 2, {transactionRef: 'T2'})]
  const m = T.buildTimeline(evs, {verdicts: new Map([['T2', {result: 'legal_reorder', source: '51'}]])})
  const l1 = m.lanes.find(l => l.transactionRef === 'T1'), l2 = m.lanes.find(l => l.transactionRef === 'T2')
  assert.equal(T.verdictLabel(l1.verdict), '未判定')
  assert.equal(T.verdictLabel(l2.verdict), '異ID合法逆順')
  assert.equal(T.verdictLabel({result: 'fail'}), '順序違反')
  assert.equal(T.verdictLabel({result: 'weird'}), '未判定')
})

test('collapse, search, range, zoom, pan, navigation', () => {
  const evs = [ev('a', 'accept', 10), ev('b', 'complete', 20, {links: {rtl: 'r1'}})]
  const col = T.buildTimeline(evs, {collapsed: T.toggleCollapse(new Set(), 'u0')})
  assert.equal(col.lanes.length, 1)
  assert.ok(T.buildTimeline(evs).lanes.length > 1)
  assert.deepEqual(T.searchId(evs, 'T1'), ['a', 'b'])
  assert.deepEqual(T.searchId(evs, ' '), [])
  assert.deepEqual(T.selectRange(5, 2), [2, 5])
  assert.equal(T.selectRange(5, NaN), null)
  assert.deepEqual(T.visibleRange(evs, [15, 30]).map(e => e.id), ['b'])
  assert.deepEqual(T.zoom([0, 100], 2, 50), [25, 75])
  assert.deepEqual(T.pan([0, 10], -5), [-5, 5])
  assert.deepEqual(T.navigationTargets(evs[1]).filter(n => n.enabled).map(n => n.kind), ['rtl'])
  assert.ok(T.navigationTargets(null).every(n => !n.enabled))
})

test('only missing ranges are fetched; error keeps previous view', () => {
  assert.deepEqual(T.missingRanges([0, 100], [[20, 40], [60, 80]]), [[0, 19], [41, 59], [81, 100]])
  assert.deepEqual(T.missingRanges([0, 10], [[0, 10]]), [])
  assert.deepEqual(T.stateBanner('error', true), {status: 'error', keepPrevious: true, retry: true})
  assert.equal(T.stateBanner('ready', true).retry, false)
})
