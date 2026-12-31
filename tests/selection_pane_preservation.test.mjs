import assert from 'node:assert/strict'
import {selectionPaneToPreserve} from '../viewer/features/spec-rtl/pointer-source-range.mjs'

for(const pane of ['spec','rtl','verification']){
  assert.equal(selectionPaneToPreserve({pane,art:'source'},{art:'source'}),pane)
  assert.equal(selectionPaneToPreserve({pane,art:'source'},{art:'other'}),null)
}
assert.equal(selectionPaneToPreserve(null,{}),null)
assert.equal(selectionPaneToPreserve({pane:'other',art:'source'},{art:'source'}),null)
