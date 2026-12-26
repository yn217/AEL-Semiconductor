import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,diffView,threeWay} from '../viewer/features/spec-rtl/spec-editor.mjs'
const mk=()=>createSpecEditor({draftId:'d1',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'})
const op=(id,s,e)=>({id,kind:'replace_span',range:{start:s,end:e},replacement:'z'})

test('read_only rejects edits; full path to submitted',async()=>{
  const e=mk();assert.throws(()=>e.apply(op('1',0,1)))
  e.startEdit();e.apply(op('1',0,1));assert.equal(e.state,'dirty')
  assert.equal(await e.validate(async()=>({ok:true})),'review_ready')
  assert.equal(await e.submit(async()=>({status:200})),'submitted')
})
test('validation failure returns to dirty; 409 gives conflict',async()=>{
  const e=mk();e.startEdit();e.apply(op('1',0,1))
  assert.equal(await e.validate(async()=>({ok:false,diagnostics:['bad']})),'dirty')
  assert.equal(await e.validate(async()=>({status:409})),'conflict')
  assert.throws(()=>e.apply(op('2',5,6)))
})

test('edits and failed requests cannot retain review readiness',async()=>{
  const e=mk();e.startEdit();e.apply(op('1',0,1))
  await assert.rejects(e.validate(async()=>{throw Error('offline')}));assert.equal(e.state,'dirty')
  await e.validate(async()=>({ok:true}));assert.ok(e.undo());assert.equal(e.state,'dirty')
  assert.ok(e.redo());await e.validate(async()=>({ok:true}))
  await assert.rejects(e.submit(async()=>({status:500})));assert.equal(e.state,'review_ready')
})
test('discard and unreachable transitions',()=>{
  const e=mk();assert.throws(()=>e.discard());e.startEdit();e.apply(op('1',0,1));e.discard()
  assert.equal(e.state,'discarded');assert.equal(e.draft.operations.length,0)
})
test('undo/redo per operation; IME composition grouped',()=>{
  const e=mk();e.startEdit()
  e.compositionStart();e.apply(op('a',0,1));e.apply({...op('b',0,1),replacement:'に'});e.apply({...op('c',0,1),replacement:'日'})
  assert.equal(e.draft.operations.length,0);e.compositionEnd()
  assert.equal(e.draft.operations.length,1)
  assert.ok(e.undo());assert.equal(e.draft.operations.length,0)
  assert.ok(e.redo());assert.equal(e.draft.operations.length,1)
  assert.equal(e.redo(),false)
})
test('overlapping ranges rejected; unknown kind rejected',()=>{
  const e=mk();e.startEdit();e.apply(op('1',0,5))
  assert.throws(()=>e.apply(op('2',4,8)));e.apply(op('3',5,8))
  assert.throws(()=>e.apply({id:'4',kind:'x'}))
})
test('close asks save/discard/cancel; cancel keeps input; save is not canonical',()=>{
  const e=mk();e.startEdit();e.apply(op('1',0,1))
  assert.deepEqual(e.close('cancel'),{closed:false,kept:1})
  assert.throws(()=>e.close('x'))
  assert.equal(e.save().canonicalChanged,false)
  assert.equal(e.close('save').closed,true)
  const f=mk();f.startEdit();f.apply(op('1',0,1));assert.equal(f.close('discard').kept,0)
})
test('diff view reports unknown impact; digest change => no auto merge',()=>{
  const d=diffView({oldText:'a',candidate:'b',impact:{requirements:['R1']}})
  assert.deepEqual(d.requirements,['R1']);assert.equal(d.anchors,'unknown')
  assert.equal(threeWay({baseDigest:'x',currentDigest:'x'}).conflict,false)
  const t=threeWay({base:'a',theirs:'b',mine:'c',baseDigest:'x',currentDigest:'y'})
  assert.equal(t.conflict,true);assert.equal(t.autoMerge,false)
})
