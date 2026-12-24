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
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.dataset = {}; this.textContent = '' }
  setAttribute(k, v) { this.attrs[k] = v }
  append(...n) { this.children.push(...n) }
  replaceChildren() { this.children = [] }
  get ownerDocument() { return doc }
  all(out = []) { out.push(this); this.children.forEach(c => c.all(out)); return out }
}
const doc = {createElement: tag => new Node(tag)}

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
console.log('interrupt_contract ok')
