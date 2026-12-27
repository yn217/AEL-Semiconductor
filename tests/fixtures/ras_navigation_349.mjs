// Exercise the actual RAS view with a small in-memory DOM.
import assert from 'node:assert/strict'
import {renderRasComparison, acceptRasResponse} from '../../viewer/features/contracts/ras-contract.mjs'

class Node {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = [] }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children = nodes }
}
const doc = {createElement: tag => new Node(tag)}
const host = new Node('host')
const findings = ['ANC-SPEC', 'ANC-RTL', 'ANC-TEST'].map(anchorRef => ({code: 'MISMATCH', anchorRef}))
const data = {snapshotId: 'S1', profileId: 'P1', controls: [],
  injections: [{targetRef: 'MEM', run: 'INJ', findings, rows: []}]}
const selected = []
renderRasComparison(doc, host, data, id => selected.push(id))
const caption = host.children[1].children[0].children.find(n => n.tag === 'caption')
assert.equal(caption.children.length, 3)
for (const button of caption.children) { assert.equal(button.disabled, false); button.onclick() }
assert.deepEqual(selected, ['ANC-SPEC', 'ANC-RTL', 'ANC-TEST'])
data.injections[0].stale = true
renderRasComparison(doc, host, data, () => assert.fail('stale anchor'))
const stale = host.children[1].children[0].children.find(n => n.tag === 'caption')
assert.ok(stale.children.every(b => b.disabled))
stale.children[0].onclick()
assert.equal(acceptRasResponse(data, 'S2', 'P1').ok, false)
assert.equal(acceptRasResponse(data, 'S1', 'P2').ok, false)
