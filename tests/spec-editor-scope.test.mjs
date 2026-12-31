import test from 'node:test'
import assert from 'node:assert/strict'
import {webcrypto} from 'node:crypto'
import {createSpecEditorDetail,encodeSpecDraft,decodeSpecDraft} from '../viewer/features/spec-rtl/spec-editor-setup.mjs'
import {createSpecEditor} from '../viewer/features/spec-rtl/spec-editor.mjs'

globalThis.crypto??=webcrypto
const hash='a'.repeat(64)
const payload={snapshotId:'S',profileId:'P',artifactId:'A',baseDigest:hash,sourceText:'abc',elements:[
  {id:'N',sourceMap:{resolved:true,anchorRef:'N',byteSpan:{start:0,end:3},digest:hash}}
]}
const operation={id:'draft:1',kind:'replace_span',targetAnchorRef:'N',
  expectedOldDigest:hash,range:{start:0,end:3},replacement:'xyz',affectedEntityRefs:[]}
const draft={artifactId:'A',baseSnapshotId:'S',baseDigest:hash,operations:[operation]}

test('late response after profile switch cannot validate a draft',async()=>{
  let profile='P', release=null, delayed=false
  const request=async()=>{
    if(delayed)await new Promise(resolve=>{release=resolve})
    return {ok:true,status:200,json:async()=>payload}
  }
  const detail=await createSpecEditorDetail({snapshot:payload,artifactId:'A',request,currentProfile:()=>profile})
  delayed=true
  const pending=detail.check(draft)
  profile='OTHER';release()
  assert.equal((await pending).status,409)
})

test('validation rejects another artifact, duplicate IDs and malformed operations',async()=>{
  const detail=await createSpecEditorDetail({snapshot:payload,artifactId:'A',
    request:async(url,options)=>({ok:true,status:200,json:async()=>options?.method==='POST'?{state:'valid',diagnostics:[]}:payload})})
  assert.equal((await detail.check(draft)).ok,true)
  assert.equal((await detail.check({...draft,artifactId:'B'})).ok,false)
  assert.equal((await detail.check({...draft,operations:[operation,operation]})).ok,false)
  assert.equal((await detail.check({...draft,operations:[null]})).ok,false)
})

test('file envelope preserves profile and rejects unscoped or foreign drafts',()=>{
  const file=encodeSpecDraft(draft,'P')
  assert.deepEqual(decodeSpecDraft(file,'P'),draft)
  assert.throws(()=>decodeSpecDraft(file,'OTHER'))
  assert.throws(()=>decodeSpecDraft(draft,'P'))
  assert.throws(()=>encodeSpecDraft(draft,''))
})

test('invalid validation and submission responses never advance state',async()=>{
  const e=createSpecEditor({draftId:'draft:d',artifactId:'A',baseSnapshotId:'S',baseDigest:hash})
  e.startEdit()
  assert.throws(()=>e.apply({...operation,range:{start:-1,end:1}}))
  assert.throws(()=>e.apply({...operation,range:{start:0.5,end:1}}))
  e.apply(operation)
  assert.equal(await e.validate(async()=>null),'dirty')
  assert.equal(await e.validate(async()=>({ok:true,diagnostics:'invalid'})),'dirty')
  assert.equal(await e.validate(async()=>({ok:true})),'review_ready')
  await assert.rejects(e.submit(async()=>({})))
  assert.equal(e.state,'review_ready')
})
