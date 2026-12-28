import assert from 'node:assert/strict'
import {verdictState, expectationText, renderMemoryContract, moveTargets} from '../viewer/features/contracts/memory-contract.mjs'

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
root = new Node('div')
const bankItem = {...item, bankArbitration: {capacityPerBank: 1, requests: [
  {port: 'r0', bank: 0, status: 'accepted'}, {port: 'w0', bank: 0, status: 'rejected', reason: 'bank_capacity_priority'}]}}
renderMemoryContract(root, {status: 'available', items: [bankItem]}, ctx, () => {})
assert.deepEqual(root.all().filter(n => n.attrs['data-port'] && n.attrs['data-state']).slice(0, 2)
  .map(n => n.attrs['data-state']), ['accepted', 'rejected'])
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [bankItem]}, {...ctx, snapshot: 'OLD'}, () => {})
assert.equal(root.all().filter(n => n.attrs['data-table'] === 'bank-arbitration').length, 0)
root = new Node('div')
const timingItem = {...item, readTiming: [{port: 'r0', acceptCycle: 4, presentCycle: 6, consumeCycle: 7, status: 'ok'}],
  timingRows: [{source: 'rtl', port: 'r0', point: 'presentCycle', expected: 6, observed: 5, status: 'mismatch'}]}
renderMemoryContract(root, {status: 'available', items: [timingItem]}, ctx, () => {})
assert.equal(root.all().find(n => n.attrs['data-point'] === 'presentCycle').attrs['data-state'], 'mismatch')
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [timingItem]}, {...ctx, snapshot: 'OLD'}, () => {})
assert.equal(root.all().find(n => n.attrs['data-point'] === 'presentCycle').attrs['data-state'], 'stale')
const selected = []
root = new Node('div')
const resetItem = {...item, lifecycleEvidence: {event: 'reset', rule: 'constant', defaultValue: 0, accessOrder: 'suppress'}}
renderMemoryContract(root, {status: 'available', items: [resetItem]}, ctx, () => {})
assert.match(root.all().find(n => n.attrs['data-lifecycle'] === 'reset').textContent, /リセット.*定数.*抑止/)
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [resetItem]}, {...ctx, snapshot: 'OLD'}, () => {})
assert.equal(root.all().filter(n => n.attrs['data-lifecycle']).length, 0)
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

const anchors = [
  {id: 'A-MEM-SAME', kind: 'spec', file: 'specs/sram.md', line: 8},
  {id: 'A-RTL-READ', kind: 'rtl', file: 'rtl/sram.sv', line: 13},
  {id: 'A-VP-SAME', kind: 'pattern', file: 'verif/sram_pattern.md', line: 3}]
const links = [
  {from: 'A-MEM-SAME', to: 'A-RTL-READ'}, {from: 'A-MEM-SAME', to: 'A-VP-SAME'},
  {from: 'A-RTL-READ', to: 'A-MEM-SAME'}, {from: 'A-VP-SAME', to: 'A-MEM-SAME'}]
assert.deepEqual(moveTargets('A-MEM-SAME', anchors, links).map(t => t.kind), ['rtl', 'pattern'])
assert.deepEqual(moveTargets('A-RTL-READ', anchors, links).map(t => t.id), ['A-MEM-SAME'])
assert.deepEqual(moveTargets('A-MISSING', anchors, links), [])
assert.deepEqual(moveTargets('A-MEM-SAME', anchors, [{from: 'A-MEM-SAME', to: 'A-GONE'}]), [])

const moving = {...item, anchorRefs: ['A-MEM-SAME'], notes: [{kind: 'read_result_missing', anchors: ['A-MEM-SAME']}]}
const moved = []
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [moving]}, {...ctx, anchors, links}, () => {}, [], t => moved.push(t))
const moves = root.all().filter(n => n.attrs['data-move'])
assert.deepEqual(moves.map(n => n.attrs['data-move']), ['rtl', 'pattern'])
moves[1].onclick()
assert.equal(moved[0].id, 'A-VP-SAME')
assert.ok(texts(root).some(t => /read_result_missing.*根拠: A-MEM-SAME/.test(t)))

root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [{...moving, anchorRefs: ['A-MISSING']}]}, {...ctx, anchors, links}, () => {})
assert.equal(root.all().filter(n => n.attrs['data-move']).length, 0)
root = new Node('div')
renderMemoryContract(root, {status: 'available', items: [moving]}, ctx, () => {})
assert.equal(root.all().filter(n => n.attrs['data-move']).length, 0, 'no anchor data means no move target')
console.log('memory_contract ok')
