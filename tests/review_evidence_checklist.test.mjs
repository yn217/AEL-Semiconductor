import test from 'node:test'
import assert from 'node:assert/strict'
import {reviewEvidenceRefs, renderReviewEvidenceChecklist} from '../viewer/services/review-evidence-checklist.mjs'

class Element {
  constructor(tag) { this.tag=tag; this.children=[]; this.isConnected=true }
  append(...items) { this.children.push(...items) }
  replaceChildren(...items) { this.children=items }
  setAttribute() {}
}

test('references are deduplicated without treating invalid entries as evidence', () => {
  assert.deepEqual(reviewEvidenceRefs(['A','A',null,'B',42]), ['A','B'])
  assert.deepEqual(reviewEvidenceRefs(null), [])
})

test('manual confirmation requires the source to be shown and remains local', async () => {
  const original=globalThis.document
  globalThis.document={createElement:tag=>new Element(tag)}
  try {
    const root=new Element('div')
    let shown=false
    renderReviewEvidenceChecklist(root,{target:'T',version:1,refs:['A']},async()=>shown)
    const [,progress,line]=root.children
    const [open,label]=line.children
    const [box]=label.children
    assert.equal(box.disabled,true)
    await open.onclick()
    assert.equal(box.disabled,true)
    shown=true
    await open.onclick()
    assert.equal(box.disabled,false)
    box.checked=true;box.onchange()
    assert.match(progress.textContent,/1 \/ 1/)
    shown=false
    await open.onclick()
    assert.equal(box.checked,false)
    assert.match(progress.textContent,/0 \/ 1/)
  } finally { globalThis.document=original }
})
