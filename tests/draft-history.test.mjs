import test from 'node:test'
import assert from 'node:assert/strict'
import {createDraftHistory} from '../viewer/features/gap-review/draft-history.mjs'

test('draft history isolates values and drops redo after a new edit',()=>{
  const initial={rows:[{text:'original'}]}
  const history=createDraftHistory(initial,3)
  const edit={rows:[{text:'edit'}]}
  history.record(edit)
  edit.rows[0].text='mutated'
  assert.equal(history.undo().rows[0].text,'original')
  assert.equal(history.dirty,false)
  assert.equal(history.redo().rows[0].text,'edit')
  history.undo()
  history.record({rows:[]})
  assert.equal(history.canRedo,false)
  assert.equal(history.dirty,true)
})
