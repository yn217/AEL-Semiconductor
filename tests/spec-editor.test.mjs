import test from 'node:test'
import assert from 'node:assert/strict'
import {createSpecEditor,diffView,threeWay,applyDraftToSource,draftHistoryShortcut} from '../viewer/features/spec-rtl/spec-editor.mjs'
const mk=()=>createSpecEditor({draftId:'d1',artifactId:'a',baseSnapshotId:'s',baseDigest:'x'})
const op=(id,s,e)=>({id,kind:'replace_span',range:{start:s,end:e},replacement:'z'})

test('opt-in draft autosave observes committed edits and undo without IME input',async()=>{
  const {createDraftAutosave}=await import('../viewer/features/spec-rtl/spec-editor.mjs')
  const editor=mk(),writes=[],removed=[]
  const save=createDraftAutosave(editor,{write:d=>{writes.push(d);return true},remove:()=>{removed.push(true);return true},delay:10000})
  editor.startEdit();editor.compositionStart();editor.apply(op('1',0,1))
  save.enable(true);assert.equal(writes.length,0)
  editor.compositionEnd();await Promise.resolve();save.flush()
  assert.equal(writes.length,1);assert.equal(writes[0].operations.length,1)
  editor.undo();await Promise.resolve();save.flush();assert.equal(removed.length,1)
  save.dispose();editor.redo();await Promise.resolve();assert.equal(writes.length,1)
})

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
  assert.equal(threeWay({}).reason,'digest_unknown')
  const t=threeWay({base:'a',theirs:'b',mine:'c',baseDigest:'x',currentDigest:'y'})
  assert.equal(t.conflict,true);assert.equal(t.autoMerge,false)
})


// Session retention is isolated by project, profile, snapshot and artifact.
{
  const {createSessionSpecDrafts}=await import('../viewer/features/spec-rtl/spec-editor.mjs')
  const store=createSessionSpecDrafts({maxEntries:1,maxBytes:1024})
  const scope={projectId:'P',profileId:'F',snapshotId:'S',artifactId:'A'}
  const draft={artifactId:'A',baseSnapshotId:'S',operations:[{replacement:'text'}]}
  assert.equal(store.write(scope,draft),true)
  draft.operations[0].replacement='changed'
  assert.equal(store.read(scope).operations[0].replacement,'text')
  assert.equal(store.read({...scope,profileId:'OTHER'}),null)
  assert.equal(store.write({...scope,artifactId:'B'},{...draft,artifactId:'B'}),false)
  assert.equal(store.write({...scope,snapshotId:'OTHER'},draft),false)
  store.remove(scope)
  assert.equal(store.has(scope),false)
}

{
  const {createResponseGate}=await import('../viewer/features/spec-rtl/spec-editor.mjs')
  const gate=createResponseGate('A'), old=gate.request()
  gate.setVersion('B');gate.setVersion('A')
  assert.equal(gate.accept(old).accepted,false)
  const current=gate.request()
  gate.setVersion('A')
  assert.equal(gate.accept(current).accepted,true)
}
test('draft preview applies UTF-8 byte ranges and preserves insert context',()=>{
  assert.equal(applyDraftToSource('あBC',[
    {kind:'insert_before',range:{start:3,end:4},replacement:'X'},
    {kind:'delete_span',range:{start:4,end:5}}
  ]),'あXB')
  assert.throws(()=>applyDraftToSource('あ',[{kind:'delete_span',range:{start:1,end:3}}]))
})

test('pending review submission locks the validated draft and rejects duplicate submissions',async()=>{
  const e=mk();e.startEdit();e.apply(op('1',0,1));await e.validate(async()=>({ok:true}))
  let finish, sent
  const pending=e.submit(draft=>{sent=draft;return new Promise(resolve=>{finish=resolve})})
  assert.equal(e.undo(),false)
  assert.throws(()=>e.apply(op('2',2,3)),/保存中/)
  assert.throws(()=>e.discard(),/保存中/)
  await assert.rejects(()=>e.submit(async()=>({status:200})),/保存中/)
  sent.operations[0].replacement='external mutation'
  assert.equal(e.draft.operations[0].replacement,'z')
  finish({status:409});assert.equal(await pending,'conflict')
  assert.equal(e.draft.operations.length,1)
})


test('draft shortcuts respect text editing, IME and available history',()=>{
  const key={key:'z',ctrlKey:true,target:{tagName:'BUTTON'}}
  assert.equal(draftHistoryShortcut(key),'undo')
  assert.equal(draftHistoryShortcut({...key,shiftKey:true}),'redo')
  assert.equal(draftHistoryShortcut({...key,key:'y'}),'redo')
  assert.equal(draftHistoryShortcut({...key,isComposing:true}),null)
  assert.equal(draftHistoryShortcut({...key,target:{tagName:'TEXTAREA'}}),null)
  const editor=mk()
  assert.deepEqual(editor.historyAvailable,{undo:false,redo:false})
  editor.startEdit()
  editor.apply({id:'op1',kind:'replace_span',range:{start:0,end:1},replacement:'x'})
  assert.deepEqual(editor.historyAvailable,{undo:true,redo:false})
  editor.undo()
  assert.deepEqual(editor.historyAvailable,{undo:false,redo:true})
})

test('previous drafts are offered only within the same project, profile and instance',async()=>{
  const {createSessionSpecDrafts}=await import('../viewer/features/spec-rtl/spec-editor.mjs')
  const data=new Map(),storage={get length(){return data.size},key:i=>[...data.keys()][i],
    getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)}
  const scope={projectId:'P',profileId:'F',snapshotId:'S1',instanceId:'I',artifactId:'A'}
  const old=createSessionSpecDrafts({storage,scope})
  assert.equal(old.write(scope,{artifactId:'A',baseSnapshotId:'S1',operations:[{replacement:'x'}]}),true)
  const current={...scope,snapshotId:'S2'},store=createSessionSpecDrafts({storage,scope:current})
  assert.equal(store.previous(current)[0].snapshotId,'S1')
  for(const changed of [{projectId:'Q'},{profileId:'G'},{instanceId:'J'},{artifactId:'B'}])
    assert.deepEqual(store.previous({...current,...changed}),[])
  assert.deepEqual(store.previous(scope),[])
})
