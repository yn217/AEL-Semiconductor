// Exercise the actual view's selection callback with a small in-memory DOM.
import assert from 'node:assert/strict'
import {renderInterruptContract} from '../../viewer/features/contracts/interrupt-contract.mjs'

class Node {
  constructor(doc, tag) { this.ownerDocument = doc; this.tag = tag; this.children = []; this.dataset = {}; this.attrs = {} }
  setAttribute(k, v) { this.attrs[k] = v }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children = nodes }
}
const doc = {createElement(tag) { return new Node(this, tag) }}
const root = new Node(doc, 'root')
const payload = {status: 'available', items: [{id: 'INT-1', snapshot: 'S1', profile: 'P1',
  rules: [{rule: 'maskStage', state: 'defined', value: 'notify_gate',
    sourceAnchorRefs: ['ANC-SPEC-1', 'ANC-RTL-1', 'ANC-TEST-1']}]}]}
const selected = []
renderInterruptContract(root, payload, {snapshot: 'S1', profile: 'P1'}, x => selected.push(x))
const button = root.children[0].children[0].children[0]
assert.equal(button.tag, 'button')
assert.equal(button.disabled, false)
button.onclick()
assert.deepEqual(selected[0].anchors, ['ANC-SPEC-1', 'ANC-RTL-1', 'ANC-TEST-1'])
assert.equal(selected[0].rule, 'maskStage')
renderInterruptContract(root, payload, {snapshot: 'S2', profile: 'P1'}, () => assert.fail('stale selection'))
assert.equal(root.children[0].children[0].children[0].disabled, true)
