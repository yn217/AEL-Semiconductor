import assert from 'node:assert/strict'
import { setupAddressSpace } from '../viewer/features/contracts/address-space.mjs'

// Exercise the viewer's actual handlers with an isolated DOM and explicit anchors.
class Element {
  constructor(tag) { this.tag = tag; this.dataset = {}; this.children = []; this.attrs = {} }
  append(...nodes) { for (const n of nodes) { n.parent = this; this.children.push(n) } }
  replaceChildren() { this.children = [] }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(n => n !== this) }
  setAttribute(k, v) { this.attrs[k] = v }
  showModal() { this.open = true }
  close() { this.open = false }
  querySelectorAll(selector) {
    const key = selector.slice(6, -1).replace(/-([a-z])/g, (_, c) => c.toUpperCase())
    return this.children.flatMap(n => [...(Object.hasOwn(n.dataset, key) ? [n] : []), ...n.querySelectorAll(selector)])
  }
  querySelector(selector) { return this.parts[selector] }
  set innerHTML(_) {
    this.parts = Object.fromEntries(['[data-as-status]', '[data-as-body]', '[data-close]', '[data-as-reload]']
      .map(k => [k, new Element('div')]))
    this.append(...Object.values(this.parts))
  }
}
globalThis.document = { body: new Element('body'), createElement: tag => new Element(tag) }
const button = new Element('button'), jumps = []
let snapshot = 'S'
const view = { snapshotId: 'S', profileId: 'P', status: 'ok', findings: [], spaces: [
  { id: 'SP', status: 'ok', regions: [{ id: 'R', status: 'ok', base: 4, end: 8,
    sourceAnchorRefs: ['SPEC', 'RTL', 'PATTERN'] }], overlaps: [], accesses: [] }] }
setupAddressSpace(button, { snapshot: { snapshotId: 'S', profileId: 'P' }, currentSnapshot: () => snapshot,
  request: async () => ({ ok: true, json: async () => view }), jump: (id, kind) => jumps.push([id, kind]) })
button.onclick()
await new Promise(resolve => setImmediate(resolve))
const dialog = document.body.children[0]
for (const anchor of ['SPEC', 'RTL', 'PATTERN']) {
  const row = dialog.parts['[data-as-body]'].querySelectorAll('[data-row]')[0]
  row.children[0].children.find(b => b.dataset.anchor === anchor).onclick()
  assert.deepEqual(jumps.at(-1), [anchor, 'source'])
  assert.equal(dialog.open, false)
  const back = document.body.querySelectorAll('[data-address-return]')[0]
  await back.onclick()
  assert.equal(dialog.open, true)
  assert.equal(dialog.parts['[data-as-body]'].querySelectorAll('[data-row]')[0].attrs['aria-current'], 'true')
}
const row = dialog.parts['[data-as-body]'].querySelectorAll('[data-row]')[0]
row.children[0].children.find(b => b.dataset.anchor === 'SPEC').onclick()
snapshot = 'S2'
await document.body.querySelectorAll('[data-address-return]')[0].onclick()
assert.equal(dialog.open, false)
