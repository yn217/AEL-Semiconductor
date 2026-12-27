import assert from 'node:assert/strict'
import {verdictState, expectationText, renderMemoryContract} from '../viewer/features/contracts/memory-contract.mjs'

const ctx = {snapshot: 'S1', profile: 'P1'}
assert.equal(verdictState('match'), 'match')
assert.equal(verdictState('mismatch'), 'mismatch')
assert.equal(verdictState('stale'), 'stale')
assert.equal(verdictState('probably-match'), 'unknown')
assert.equal(verdictState(undefined), 'unknown')
assert.equal(verdictState('toString'), 'unknown')
assert.equal(expectationText({state: 'value', value: 18}), '18')
assert.equal(expectationText({state: 'unknown', value: null}), '未判定')
assert.equal(expectationText({state: 'undefined'}), '仕様上未定義')
assert.equal(expectationText(null), '未判定')

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.textContent = '' }
  setAttribute(k, v) { this.attrs[k] = v }
  append(...n) { this.children.push(...n) }
  replaceChildren() { this.children = [] }
  get ownerDocument() { return doc }
  all(out = []) { out.push(this); this.children.forEach(c => c.all(out)); return out }
}
const doc = {createElement: tag => new Node(tag)}
const texts = root => root.all().map(n => n.textContent)

let root = new Node('div')
renderMemoryContract(root, {status: 'unknown', items: [], reason: 'no reviewed memory contract data'}, ctx, () => {})
assert.match(root.children[0].textContent, /未判定/)
assert.equal(root.children.length, 1)

const item = {
  snapshot: 'S1', profile: 'P1',
  portCombinations: [{portPair: ['r0', 'w0'], addressRelation: 'same_address'}],
  pre: [{address: 3, value: 18}],
  post: [{address: 3, state: 'value', value: 52, reason: null}],
  reads: [{port: 'r0', state: 'unknown', value: null, reason: 'rule not stated'}],
  rows: [
    {source: 'rtl', kind: 'read', key: 'r0', expected: {state: 'unknown', value: null}, observed: 18, status: 'unknown'},
    {source: 'rtl', kind: 'memory', key: 3, expected: {state: 'value', value: 52}, observed: 52, status: 'match'},
    {source: 'macro', kind: 'memory', key: 3, expected: {state: 'value', value: 52}, observed: 9, status: 'bogus'}],
  notes: [{kind: 'read_result_missing'}]}
const log = []
const selected = []
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [item]}, ctx, s => selected.push(s), log)
const rows = root.all().filter(n => n.attrs['data-source'] && n.attrs['data-kind'])
assert.deepEqual(rows.map(r => r.attrs['data-state']), ['unknown', 'match', 'unknown'])
assert.ok(!rows[0].textContent.includes('18'), 'unknown verdict must not show a value')
assert.ok(!rows[2].textContent.includes('9'), 'unrecognised status must not show a value')
assert.ok(texts(root).some(t => /^r0 \| 未判定/.test(t)))
assert.ok(texts(root).some(t => /read_result_missing.*未判定/.test(t)))
assert.ok(texts(root).some(t => /^3 \| 52/.test(t)))
const button = rows[1].children.find(c => c.tag === 'button')
button.onclick()
assert.deepEqual(selected, log)
assert.equal(selected[0].source, 'rtl')
assert.equal(selected[0].snapshot, 'S1')

root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [item]}, {snapshot: 'S1', profile: null}, () => {})
const nullContext = root.all().filter(n => n.attrs['data-source'] && n.attrs['data-kind']).map(r => r.attrs['data-state'])
assert.deepEqual(nullContext, ['unknown', 'match', 'unknown'], 'a row Core judged match must not be re-judged stale by the viewer')

root = new Node('div')
const coreStale = {...item, rows: [{...item.rows[1], status: 'stale'}]}
renderMemoryContract(root, {status: 'available', items: [coreStale]}, {snapshot: 'S2', profile: 'P1'}, () => {})
const stale = root.all().filter(n => n.attrs['data-source'] && n.attrs['data-kind']).map(r => r.attrs['data-state'])
assert.deepEqual(stale, ['stale'])
console.log('memory_contract ok')
