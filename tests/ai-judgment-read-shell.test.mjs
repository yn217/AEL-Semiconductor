import test from 'node:test'
import assert from 'node:assert/strict'
import {createJudgmentReadShell} from '../viewer/features/ai-review/ai-judgment-read-shell.mjs'

class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.attrs = {}; this.width = 1200 }
  setAttribute(k, v) { this.attrs[k] = v }
  append(...nodes) { for (const n of nodes) { n.parentElement = this; this.children.push(n) } }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes) }
  getBoundingClientRect() { return {width: this.width} }
  get nextElementSibling() { const a = this.parentElement?.children || []; return a[a.indexOf(this) + 1] }
  after(n) {
    if (n.parentElement) {
      const old = n.parentElement.children; old.splice(old.indexOf(n), 1)
    }
    const p = this.parentElement; n.parentElement = p; p.children.splice(p.children.indexOf(this) + 1, 0, n)
  }
}
const doc = {createElement: tag => new Element(tag)}
function fixture() {
  const outer = new Element('outer'), area = new Element('area'), workspace = new Element('workspace')
  const left = new Element('spec'), right = new Element('rtl'); outer.append(area); area.append(workspace)
  workspace.append(left, right)
  const shell = createJudgmentReadShell(doc, workspace, {snapshotId:'s1', profileId:'p1'}, () => {})
  return {outer, area, workspace, left, right, shell}
}
test('right and bottom keep the comparison workspace and do not add input controls', () => {
  const {outer, area, workspace, left, right, shell} = fixture()
  shell.show()
  assert.equal(shell.panel.dataset.placement, 'bottom'); assert.equal(outer.children[1], shell.panel)
  shell.panel.children[0].children[1].onclick()
  assert.equal(shell.panel.dataset.placement, 'right'); assert.equal(area.children[1], shell.panel)
  shell.panel.children[0].children[2].onclick()
  assert.deepEqual(workspace.children, [left, right]); assert.equal(outer.children[1], shell.panel)
  assert.deepEqual(shell.panel.children[0].children.map(n => n.tag), ['strong','button','button','button'])
  shell.panel.children[0].children[3].onclick(); assert.equal(shell.panel.hidden, true)
})
test('invalid or mismatched judgments never enter the selected list', () => {
  const {shell} = fixture(); shell.select('R1'); shell.show()
  assert.throws(() => shell.setResults(null), TypeError)
  shell.setResults([{snapshotId:'s2',profileId:'p1',requirementId:'R1'},
    {snapshotId:'s1',profileId:'p1',requirementId:'R1',targetId:'R1',summary:'local'},
    {snapshotId:'s1',profileId:'p1',requirementId:'R2'}])
  const list = shell.panel.children[1]
  assert.equal(list.children.length, 1); assert.equal(list.children[0].tag, 'article')
  shell.panel.children[0].children[1].onclick()
  assert.equal(shell.layout(800), 'bottom')
  assert.equal(shell.layout(1200), 'right')
})
