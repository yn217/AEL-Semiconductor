import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,restoreSpecDraft} from '../viewer/features/spec-rtl/spec-editor.mjs'

const digest='a'.repeat(64)
const identity={draftId:'draft:new',artifactId:'ART-1',baseSnapshotId:'S1',baseDigest:digest}
const op={id:'draft:old',kind:'replace_span',range:{start:1,end:5},targetAnchorRef:'ANC-1',
  expectedOldDigest:digest,replacement:'new',affectedEntityRefs:['REQ-1']}
const saved={...identity,draftId:'draft:old',operations:[op]}
const editor=()=>{const e=createSpecEditor(identity);e.startEdit();return e}

test('restore revalidates anchors and keeps the canonical source unchanged',async()=>{
  const e=editor()
  let checked
  await restoreSpecDraft(e,saved,async draft=>{checked=draft;return {ok:true}})
  assert.equal(checked.baseDigest,digest)
  assert.equal(e.state,'dirty')
  assert.equal(e.draft.operations[0].replacement,'new')
  await assert.rejects(()=>restoreSpecDraft(e,saved,async()=>({ok:true})),/空の編集画面/)
})

test('stale or invalid drafts leave the editor untouched',async()=>{
  const e=editor()
  await assert.rejects(()=>restoreSpecDraft(e,{...saved,baseSnapshotId:'S0'},async()=>({ok:true})),/一致/)
  await assert.rejects(()=>restoreSpecDraft(e,saved,async()=>({status:409})),/版が変わ/)
  await assert.rejects(()=>restoreSpecDraft(e,{...saved,operations:[op,op]},async()=>({ok:true})),/重複/)
  assert.equal(e.state,'editing')
  assert.equal(e.draft.operations.length,0)
})
