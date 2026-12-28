import assert from 'node:assert/strict'
import test from 'node:test'
import * as T from '../viewer/features/waveform/transaction-timeline.mjs'

// Minimal DOM: just enough for renderTimeline.
class El {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.dataset = {}; this.children = []; this.style = {}; this.textContent = '' }
  setAttribute(k, v) { this.attrs[k] = String(v) }
  append(...n) { this.children.push(...n) }
  replaceChildren(...n) { this.children = n }
  get(name) {
    if (name in this.attrs) return this.attrs[name]
    const camel = name.replace(/^data-/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase())
    return camel in this.dataset ? String(this.dataset[camel]) : undefined
  }
  all(out = []) { out.push(this); for (const c of this.children) c.all(out); return out }
}
const doc = {createElement: tag => new El(tag)}
const ev = (id, kind, t, o = {}) => ({id, transactionRef: 'T1', instanceRef: 'u0', channelRef: 'wr', domainRef: 'clk', eventKind: kind, absoluteTime: t, localEdge: t, origin: 'observed', ...o})
const draw = (events, opts = {}, render = {}) => {
  const host = new El('div')
  const model = T.buildTimeline(events, opts)
  T.renderTimeline(doc, host, model, {view: [0, 100], onSelect: () => {}, onCollapse: () => {}, ...render})
  return {host, nodes: host.all(), model}
}

test('lanes are rendered per origin with ids and markers/spans as selectable items', () => {
  const {nodes} = draw([ev('a', 'accept', 10), ev('d', 'complete', 30), ev('e', 'accept', 10, {origin: 'expected'})])
  const origins = nodes.filter(n => n.get('data-lane-origin')).map(n => n.get('data-lane-origin')).sort()
  assert.deepEqual(origins, ['expected', 'observed'])
  const items = nodes.filter(n => n.get('data-event-id'))
  assert.ok(items.some(n => n.get('data-item') === 'marker' && n.get('data-kind') === 'accept'))
  assert.ok(items.some(n => n.get('data-item') === 'span' && n.get('data-kind') === 'active'))
})

test('stall is a hatched span, distinct from the solid active span', () => {
  const {nodes} = draw([ev('a', 'accept', 10), ev('s', 'stall', 12, {endAt: 14}), ev('d', 'complete', 30)])
  const stall = nodes.find(n => n.get('data-kind') === 'stall')
  const active = nodes.find(n => n.get('data-kind') === 'active')
  assert.match(stall.style.background, /repeating-linear-gradient/)
  assert.doesNotMatch(active.style.background, /repeating/)
})

test('without a Core verdict the lane says 未判定, never a confirmed result', () => {
  const {nodes} = draw([ev('a', 'accept', 1), ev('b', 'accept', 2, {transactionRef: 'T2'})])
  const lanes = nodes.filter(n => n.get('data-lane-origin'))
  assert.ok(lanes.every(l => l.get('data-verdict') === 'unknown'))
  assert.ok(lanes.every(l => l.children[0].textContent.includes('未判定')))
  assert.ok(lanes.every(l => !/順序違反|順序OK/.test(l.children[0].textContent)))
})

test('a Core verdict is shown with its source; the UI does not add one for reversed different IDs', () => {
  const verdicts = T.acceptVerdicts({T1: {result: 'legal_reorder', source: '64'}})
  const {nodes} = draw([ev('a', 'accept', 5), ev('b', 'accept', 2, {transactionRef: 'T2'})], {verdicts})
  const byTx = Object.fromEntries(nodes.filter(n => n.get('data-lane-origin')).map(n => [n.children[0].textContent.split(' ')[0], n]))
  assert.equal(byTx.T1.get('data-verdict'), 'legal_reorder')
  assert.match(byTx.T1.children[0].textContent, /異ID合法逆順 \(64\)/)
  assert.equal(byTx.T2.get('data-verdict'), 'unknown')
})

test('acceptVerdicts drops entries without a known result or a source', () => {
  const m = T.acceptVerdicts({A: {result: 'fail', source: '51'}, B: {result: 'maybe', source: '51'}, C: {result: 'pass'}, D: null})
  assert.deepEqual([...m.keys()], ['A'])
  assert.equal(T.acceptVerdicts(null).size, 0)
})

test('reset interruption, no response and open end are separate lane statuses in the DOM', () => {
  const cov = [{start: 0, end: 100}]
  const {nodes} = draw([ev('a', 'accept', 10), ev('r', 'reset', 12), ev('b', 'accept', 20, {transactionRef: 'T2'}),
    ev('c', 'accept', 150, {transactionRef: 'T3'})], {coverage: cov, axis: 'time'})
  const status = Object.fromEntries(nodes.filter(n => n.get('data-lane-origin')).map(n => [n.children[0].textContent.split(' ')[0], n.get('data-status')]))
  assert.equal(status.T1, 'reset_interrupted')
  assert.equal(status.T2, 'no_response')
  assert.equal(status.T3, 'open_end')
})

test('items outside the visible window are not drawn; a gap splits the drawn span', () => {
  const {nodes} = draw([ev('a', 'accept', 10), ev('d', 'complete', 90), ev('z', 'request', 500)], {gaps: [{start: 30, end: 60}]})
  assert.ok(!nodes.some(n => n.get('data-event-id') === 'z'))
  const spans = nodes.filter(n => n.get('data-kind') === 'active').map(n => [n.get('data-start'), n.get('data-end')])
  assert.deepEqual(spans, [['10', '30'], ['60', '90']])
})

test('collapsed instance hides channel and transaction rows', () => {
  const {nodes} = draw([ev('a', 'accept', 10)], {collapsed: new Set(['u0'])})
  assert.equal(nodes.filter(n => n.get('data-lane-kind') === 'channel').length, 0)
  assert.equal(nodes.filter(n => n.get('data-lane-origin')).length, 0)
  assert.equal(nodes.filter(n => n.get('data-collapse')).length, 1)
})

test('selected event is reflected in aria-selected', () => {
  const {nodes} = draw([ev('a', 'accept', 10)], {}, {selected: 'a'})
  assert.equal(nodes.find(n => n.get('data-event-id') === 'a').get('aria-selected'), 'true')
})

test('a reset after completion does not interrupt an already completed transaction', () => {
  const {model}=draw([ev('a','accept',10),ev('d','complete',20),ev('r','reset',30)])
  const lane=model.lanes.find(l=>l.kind==='transaction')
  assert.equal(lane.status,'completed_no_response_record')
  assert.deepEqual(lane.items.filter(i=>i.pattern==='active').map(i=>[i.start,i.end]),[[10,20]])
})

test('different domains never create an inferred active interval across lanes',()=>{
  const {model}=draw([ev('a','accept',10),ev('b','complete',30,{domainRef:'other'})])
  const lanes=model.lanes.filter(l=>l.kind==='transaction')
  assert.equal(lanes.length,2)
  assert.ok(lanes.every(l=>!l.items.some(i=>i.pattern==='active'&&!i.openEnd)))
})

test('active spans retain start and end event references across a dump gap',()=>{
  const {model}=draw([ev('a','accept',10),ev('b','complete',30)],{gaps:[{start:15,end:20}]})
  const spans=model.lanes.find(l=>l.kind==='transaction').items.filter(i=>i.pattern==='active')
  assert.deepEqual(spans.map(i=>[i.startRef,i.endRef]),[['a','b'],['a','b']])
})

test('a dump gap prevents a no-response conclusion and profile mismatch is rejected', () => {
  const {model}=draw([ev('a','accept',10)],{coverage:[{start:0,end:100}],gaps:[{start:15,end:20}]})
  assert.equal(model.lanes.find(l=>l.kind==='transaction').status,'open_end')
  const response={snapshotId:'s',profileId:'p',axis:'time',events:[],gaps:[],coverage:[],unplaced:[],excluded:[]}
  assert.equal(T.acceptTimelineResponse(response,'s','time','other').reason,'profile-mismatch')
})

test('unsorted overlapping gaps are merged before splitting spans', () => {
  const model = T.buildTimeline([ev('a','accept',0),ev('b','complete',100)], {
    gaps:[{start:60,end:80},{start:20,end:45},{start:35,end:65},{start:90,end:95}]
  })
  assert.deepEqual(model.lanes.find(l=>l.kind==='transaction').items
    .filter(i=>i.pattern==='active').map(i=>[i.start,i.end]), [[0,20],[80,90],[95,100]])
})

test('large transaction histories avoid argument limits and skip unrelated gaps', () => {
  const events = Array.from({length:150000}, (_,i)=>ev(String(i), i===0?'accept':'request', i))
  const gaps = Array.from({length:20000}, (_,i)=>({start:-50000+i*2,end:-49999+i*2}))
  const lane = T.buildTimeline(events,{gaps}).lanes.find(l=>l.kind==='transaction')
  assert.equal(lane.items.at(-1).end,149999)
  assert.equal(lane.status,'open_end')
})

test('response from another snapshot or axis is rejected; malformed is invalid', () => {
  const ok = {snapshotId: 's', axis: 'time', events: [], gaps: [], coverage: [], unplaced: [], excluded: []}
  assert.deepEqual(T.acceptTimelineResponse(ok, 's', 'time'), {ok: true})
  assert.equal(T.acceptTimelineResponse(ok, 't', 'time').reason, 'snapshot-mismatch')
  assert.equal(T.acceptTimelineResponse(ok, 's', 'cycle').reason, 'axis-mismatch')
  assert.equal(T.acceptTimelineResponse({snapshotId: 's'}, 's', 'time').reason, 'invalid')
  assert.equal(T.acceptTimelineResponse(null, 's', 'time').reason, 'invalid')
})

test('viewEvents flattens absoluteTime; a missing tick stays unplaced', () => {
  const [a, b] = T.viewEvents([ev('a', 'accept', 1, {absoluteTime: {tick: 7, unit: 'ps', base: 'r'}}), ev('b', 'accept', 1, {absoluteTime: undefined})])
  assert.equal(a.absoluteTime, 7)
  assert.equal(b.absoluteTime, null)
  assert.deepEqual(T.buildTimeline([b]).unplaced, ['b'])
})

test('mergeWindow keeps one copy per event/gap and records the fetched range', () => {
  const empty = {events: new Map(), have: [], gaps: [], coverage: []}
  const r1 = {range: [0, 9], events: [ev('a', 'accept', 1)], gaps: [{id: 'g', start: 2, end: 3}], coverage: []}
  const merged = T.mergeWindow(T.mergeWindow(empty, r1), {...r1, range: [5, 14]})
  assert.equal(merged.events.size, 1)
  assert.equal(merged.gaps.length, 1)
  assert.deepEqual(merged.have, [[0, 9], [5, 14]])
  assert.deepEqual(T.missingRanges([0, 20], merged.have), [[15, 20]])
})

test('filterEvents matches transaction, instance and channel; empty text keeps all', () => {
  const es = [ev('a', 'accept', 1), ev('b', 'accept', 1, {transactionRef: 'X9', instanceRef: 'u1', channelRef: 'rd'})]
  assert.equal(T.filterEvents(es, '').length, 2)
  assert.deepEqual(T.filterEvents(es, 'X9').map(e => e.id), ['b'])
  assert.deepEqual(T.filterEvents(es, 'wr').map(e => e.id), ['a'])
  assert.deepEqual(T.filterEvents(es, 'zzz'), [])
})
