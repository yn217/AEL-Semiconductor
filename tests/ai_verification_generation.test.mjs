import assert from 'node:assert/strict'
import test from 'node:test'
import { buildRows, nextUnprocessed, applyFilter, renderHtml, mountGenerationView, keyOf } from '../viewer/features/verification-plan/ai-verification-generation.mjs'

const ctx = {snapshotId: 'S2', profileId: 'P', viewpointVersion: 'v1'}
const tk = o => ({obligationId: o, profileId: 'P', viewpointVersion: 'v1'})
const ok = (o, extra = {}) => ({targetKey: tk(o), snapshotId: 'S2', stimulus: 'push', expected: 'count+1', expectedOrigin: 'approved_spec',
  observables: ['count'], sourceAnchorRefs: ['A1'], preconditions: ['reset done'], timing: 'next clk', refutation: 'inverted cond checked', ...extra})
const targets = ['O1', 'O2', 'O3', 'O4', 'O5'].map(o => ({targetKey: tk(o), viewpoint: o === 'O3' ? 'reset' : 'normal', specText: 'spec ' + o}))
const rows = results => buildRows(targets, results, ctx)

test('valid candidate processed; missing response queued with unknown fields', () => {
  const r = rows([ok('O1')])
  assert.equal(r[0].state, 'processed')
  assert.equal(r[1].state, 'queued'); assert.equal(r[1].stimulus, 'unknown'); assert.equal(r[1].reason, 'no response')
})
test('stale snapshot, stimulus-only, TBD, failed, profile mismatch', () => {
  const r = rows([ok('O1', {snapshotId: 'S1'}), ok('O2', {expected: undefined}),
    ok('O3', {expected: undefined, expectedOrigin: 'TBD'}), ok('O4', {status: 'failed', reason: 'budget'})])
  assert.equal(r[0].state, 'stale')
  assert.equal(r[1].state, 'incomplete'); assert.equal(r[1].expected, 'unknown')
  assert.equal(r[2].expected, 'TBD')
  assert.equal(r[3].state, 'failed'); assert.equal(r[3].reason, 'budget')
  const p = buildRows([{targetKey: {...tk('O1'), profileId: 'Q'}}], [], ctx)
  assert.equal(p[0].state, 'stale')
  assert.equal(buildRows([{targetKey: {obligationId: 'X'}}], [], ctx)[0].state, 'needs_input')
})
test('missing refutation is not validated', () => {
  assert.equal(rows([ok('O1', {refutation: undefined})])[0].state, 'review_pending')
})

test('persisted reviewed candidates retain their independent evidence and review state', () => {
  const candidate={stimulus:[{id:'S',action:'write'}],expected:[{timing:'next edge',expected:'hold'}],
    expectedOrigin:'approved_spec',observables:['count'],sourceAnchorRefs:['A1'],
    refutation:{checks:{retention:true}},method:'simulation',detectionRationale:'detect overwrite'}
  const r=rows([{targetKey:tk('O1'),snapshotId:'S2',status:'needs_review',candidates:[candidate]},
    {targetKey:tk('O2'),snapshotId:'S2',status:'blocked',reason:'budget'}])
  assert.equal(r[0].state,'needs_review');assert.equal(r[0].processed,true)
  assert.match(r[0].refutation,/retention/);assert.match(r[0].timing,/next edge/)
  assert.equal(r[1].state,'blocked');assert.equal(r[1].reason,'budget')
  assert.match(renderHtml(r,{filter:{},selected:r[0].key}),/候補一覧/)
})
test('next unprocessed keeps filter and selection, reports boundary', () => {
  const r = rows([ok('O1'), ok('O2'), ok('O5')])
  let s = {filter: {}, selected: r[0].key}
  s = nextUnprocessed(r, s); assert.equal(s.selected, r[2].key)
  s = nextUnprocessed(r, s); assert.equal(s.selected, r[3].key)
  s = nextUnprocessed(r, s); assert.equal(s.boundary, true); assert.equal(s.selected, r[3].key)
  const f = {filter: {viewpoint: 'reset'}, selected: r[0].key}
  const g = nextUnprocessed(r, f)
  assert.equal(g.selected, r[2].key); assert.deepEqual(g.filter, {viewpoint: 'reset'})
  assert.equal(nextUnprocessed(r, g).boundary, true)
  assert.deepEqual(applyFilter(r, {viewpoint: 'reset'}).map(x => x.key), [r[2].key])
})
test('mounted view: next button keeps filter and selection, logs operations', () => {
  const r = rows([ok('O1'), ok('O2'), ok('O5')])
  let h
  const root = {dataset: {}, innerHTML: '', addEventListener: (_, f) => { h = f }}
  const click = dataset => h({target: {closest: () => ({dataset})}})
  mountGenerationView(root, r, {selected: r[0].key})
  click({action: 'filter', viewpoint: 'normal'})
  assert.equal(root.dataset.filter, 'normal'); assert.equal(root.dataset.selected, r[0].key)
  click({action: 'next'})
  assert.equal(root.dataset.selected, r[3].key); assert.equal(root.dataset.filter, 'normal')
  click({action: 'next'})
  assert.equal(root.dataset.selected, r[3].key); assert.equal(root.dataset.boundary, 'true')
  click({key: r[4].key})
  assert.equal(root.dataset.selected, r[4].key); assert.equal(root.dataset.boundary, 'false')
  assert.deepEqual(root.__log.map(l => l.op), ['filter', 'next', 'next', 'select'])
})
test('render has three zones and escapes', () => {
  const r = rows([ok('O1', {stimulus: '<b>'})])
  const html = renderHtml(r, {filter: {}, selected: r[0].key})
  for (const z of ['list', 'spec', 'pattern', 'refutation']) assert.match(html, new RegExp(`data-zone="${z}"`))
  assert.ok(!html.includes('<b>')); assert.match(html, /aria-selected/)
})

test('scoped keys cannot collide and stale or duplicate results do not count', () => {
  assert.notEqual(keyOf({obligationId:'A|B',profileId:'C',viewpointVersion:1}),
    keyOf({obligationId:'A',profileId:'B|C',viewpointVersion:1}))
  const r=rows([{targetKey:tk('O1'),snapshotId:'S1',status:'failed',reason:'old'},ok('O2'),ok('O2')])
  assert.equal(r[0].state,'stale');assert.equal(r[1].state,'blocked')
  assert.equal(r[0].processed,false);assert.equal(r[1].processed,false)
})

test('filter changes select a visible target', () => {
  const r=rows([ok('O1')]);let click
  const root={dataset:{},innerHTML:'',addEventListener:(_,fn)=>{click=fn}}
  mountGenerationView(root,r,{selected:r[0].key})
  click({target:{closest:()=>({dataset:{action:'filter',viewpoint:'reset'}})}})
  assert.equal(root.dataset.selected,r[2].key)
})
