import assert from 'node:assert/strict'
import {ruleState, ruleText, evidenceText, renderInterruptContract} from '../viewer/features/contracts/interrupt-contract.mjs'

const ctx = {snapshot: 'S1', profile: 'P1'}
const defined = {rule: 'maskStage', state: 'defined', value: 'notify_gate'}
const unknown = {rule: 'polarity', state: 'unknown', value: null}
assert.equal(ruleState(defined, null, ctx), 'defined')
assert.equal(ruleState(unknown, null, ctx), 'unknown')
assert.equal(ruleState({state: 'probably'}, null, ctx), 'unknown')
assert.equal(ruleState(null, null, ctx), 'unknown')
assert.equal(ruleState(defined, {snapshot: 'S0', profile: 'P1'}, ctx), 'stale')
assert.equal(ruleState(defined, {snapshot: 'S1', profile: 'P2'}, ctx), 'stale')
assert.equal(ruleText(defined, 'defined'), 'maskStage: notify_gate')
assert.equal(ruleText(unknown, 'unknown'), 'polarity: 未判定')
assert.equal(evidenceText([]), '根拠なし')
assert.equal(evidenceText(undefined), '根拠なし')
assert.equal(evidenceText(['A1', 'A2']), 'A1, A2')

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.style = {}; this.textContent = '' }
  setAttribute(k, v) { this.attrs[k] = v }
  append(...n) { this.children.push(...n) }
  replaceChildren() { this.children = [] }
  get ownerDocument() { return doc }
  all(out = []) { out.push(this); this.children.forEach(c => c.all(out)); return out }
}
const doc = {createElement: tag => new Node(tag), createElementNS: (_ns, tag) => new Node(tag)}

let root = new Node('div')
renderInterruptContract(root, {status: 'unknown', items: [], reason: 'no reviewed interrupt contract data'}, ctx, () => {})
assert.match(root.children[0].textContent, /未判定/)
assert.equal(root.children.length, 1)

const item = {
  id: 'INT-1', snapshot: 'S1', profile: 'P1', sourceAnchorRefs: ['A1'],
  rules: [
    {rule: 'maskStage', state: 'defined', value: 'notify_gate', sourceAnchorRefs: ['A1']},
    {rule: 'polarity', state: 'unknown', value: 'high', sourceAnchorRefs: []},
    {rule: 'clearSetPriority', state: 'bogus', value: 'hw_set', sourceAnchorRefs: []}],
  findings: [{code: 'POLARITY_UNKNOWN', status: 'unknown', sourceAnchorRefs: []}, {code: 'CSR_RESET_MISMATCH', sourceAnchorRefs: ['A1']}]}
const log = []
const selected = []
root = new Node('div')
renderInterruptContract(root, {status: 'available', items: [item]}, ctx, s => selected.push(s), log)
const rules = root.all().filter(n => n.attrs['data-rule'] && n.tag === 'div')
assert.deepEqual(rules.map(r => r.attrs['data-state']), ['defined', 'unknown', 'unknown'])
assert.ok(rules[0].textContent.includes('notify_gate'))
assert.ok(!rules[1].textContent.includes('high'), 'unknown rule must not show a value')
assert.ok(!rules[2].textContent.includes('hw_set'), 'unrecognised state must not show a value')
assert.ok(rules[1].textContent.includes('根拠なし'))
const findings = root.all().filter(n => n.attrs['data-finding'])
assert.match(findings[0].textContent, /POLARITY_UNKNOWN \(未判定\) \[根拠なし\]/)
assert.match(findings[1].textContent, /CSR_RESET_MISMATCH \[A1\]/)
rules[0].children.find(c => c.tag === 'button').onclick()
assert.deepEqual(selected, log)
assert.deepEqual(selected[0].anchors, ['A1'])
assert.equal(selected[0].snapshot, 'S1')

root = new Node('div')
renderInterruptContract(root, {status: 'available', items: [item]}, {snapshot: 'S2', profile: 'P1'}, () => {})
const stale = root.all().filter(n => n.attrs['data-rule'] && n.tag === 'div').map(r => r.attrs['data-state'])
assert.deepEqual(stale, ['stale', 'stale', 'stale'])
assert.ok(!root.all().some(n => n.tag === 'div' && n.attrs['data-rule'] && /notify_gate/.test(n.textContent)))
root = new Node('div')
renderInterruptContract(root, {status: 'available', items: [{...item, routes: undefined, trace: undefined}]}, ctx, () => {})
assert.ok(root.all().some(n => n.attrs['data-route-status'] === 'unknown'))
assert.ok(root.all().some(n => n.attrs['data-trace-status'] === 'unknown'))

const routed = {
  ...item,
  routes: [
    {route: {id: 'R1', anchorRef: 'A-R1'}, source: {id: 'INT-1', anchorRef: 'A1'}, csr: null, csrDeclared: true,
      destination: {id: 'D1', anchorRef: 'A-D1'}, status: 'unknown', missing: [{kind: 'csr', ref: 'C9'}]},
    {route: {id: 'R2'}, source: {id: 'INT-1', anchorRef: 'A1'}, csr: null, csrDeclared: false,
      destination: {id: 'D1', anchorRef: 'A-D1'}, status: 'resolved', missing: []}],
  trace: [
    {cycle: 0, rawEvent: 1, mask: 1, observed: {pending: 1, irq: 0}, expected: {pending: 1}, comparison: {pending: 'match', irq: 'no_expectation'}, sourceAnchorRefs: ['A1']},
    {cycle: 1, rawEvent: 0, mask: 0, observed: {pending: 1, irq: 1}, expected: {irq: 0}, comparison: {pending: 'no_expectation', irq: 'mismatch'}, sourceAnchorRefs: ['A1']}]}
root = new Node('div')
const traced = []
renderInterruptContract(root, {status: 'available', items: [routed]}, ctx, s => traced.push(s))
const routeRows = root.all().filter(n => n.attrs['data-route'] && n.tag === 'div')
assert.deepEqual(routeRows.map(r => r.attrs['data-state']), ['unknown', 'resolved'])
assert.equal(routeRows[0].textContent, 'R1: INT-1 → CSR 未解決 → D1 未判定 [A-R1, A1, A-D1]')
assert.equal(routeRows[1].textContent, 'R2: INT-1 → CSR 未宣言 → D1 確定 [A1, A-D1]')
assert.deepEqual(root.all().filter(n => n.attrs['data-cycle'] && n.tag === 'tr').map(n => n.attrs['data-state']), ['match', 'mismatch'])
assert.ok(root.all().some(n => n.tag === 'td' && n.textContent === '不一致'))
assert.ok(root.all().some(n => n.tag === 'td' && n.textContent === '期待なし'))
root.all().find(n => n.tag === 'button' && n.attrs['data-cycle'] === '1').onclick()
assert.equal(traced[0].cycle, 1)
assert.deepEqual(traced[0].anchors, ['A1'])
assert.equal(traced[0].snapshot, 'S1')

root = new Node('div')
renderInterruptContract(root, {status: 'available', items: [{...item, trace: [
  {cycle: 0, observed: {}, expected: {}, comparison: {pending: 'no_expectation', irq: 'no_expectation'}}]}]}, ctx, () => {})
assert.equal(root.all().find(n => n.tag === 'tr' && n.attrs['data-cycle'] === '0').attrs['data-state'], 'unknown')

root = new Node('div')
renderInterruptContract(root, {status: 'available', items: [routed]}, {snapshot: 'S1', profile: 'P2'}, () => {})
assert.ok(root.all().filter(n => n.attrs['data-route'] && n.tag === 'div').every(n => n.attrs['data-state'] === 'stale'))
assert.ok(root.all().filter(n => n.attrs['data-cycle'] && n.tag === 'tr').every(n => n.attrs['data-state'] === 'stale'))
console.log('interrupt_contract ok')
